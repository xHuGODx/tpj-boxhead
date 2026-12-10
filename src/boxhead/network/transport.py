"""Nonblocking, bounded TCP transport for one peer."""
import errno
import ipaddress
import json
import select
import socket
from math import isfinite
import struct
from collections import deque
from time import monotonic

PORT = 47632
PROTOCOL = 1
COMMAND_LIMIT = 8192
SNAPSHOT_LIMIT = 4 * 1024 * 1024
BUFFER_LIMIT = 2 * SNAPSHOT_LIMIT
_HEADER = struct.Struct("!I")


class ConnectionLost(Exception):
    pass


def parse_address(value: str) -> tuple[str, int]:
    host, _, port = value.strip().partition(":")
    host = str(ipaddress.IPv4Address(host))
    port_number = int(port) if port else PORT
    if not 1 <= port_number <= 65535:
        raise ValueError("Port must be between 1 and 65535")
    return host, port_number


def local_address() -> str:
    try:
        # UDP connect chooses a local route without transmitting a datagram.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))
            return probe.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def listen(port: int) -> socket.socket:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("0.0.0.0", port))
        listener.listen(1)
        listener.setblocking(False)
    except OSError:
        listener.close()
        raise
    return listener


class Peer:
    def __init__(self, sock: socket.socket, incoming_limit: int, connecting: bool = False):
        self.socket = sock
        sock.setblocking(False)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.connecting = connecting
        self.incoming_limit = incoming_limit
        self._incoming = bytearray()
        self._outgoing = deque()
        self._snapshot = None
        self._offset = 0
        self._queued = 0
        self.last_received = self.last_sent = monotonic()

    @classmethod
    def connect(cls, endpoint):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.setblocking(False)
            error = sock.connect_ex(endpoint)
            pending = {errno.EINPROGRESS, errno.EWOULDBLOCK, errno.EALREADY, 10035, 10036, 10037}
            if error and error not in pending:
                raise OSError(error, "Could not connect")
            return cls(sock, SNAPSHOT_LIMIT, bool(error))
        except OSError:
            sock.close()
            raise

    def send(self, kind, payload=None, *, replaceable=False):
        data = json.dumps({"v": PROTOCOL, "type": kind, "data": payload},
                          separators=(",", ":"), allow_nan=False).encode("utf-8")
        if len(data) > SNAPSHOT_LIMIT:
            raise ConnectionLost("Match state exceeds the network frame limit")
        frame = _HEADER.pack(len(data)) + data
        if replaceable:
            self._snapshot = frame
        else:
            if self._queued + len(frame) > BUFFER_LIMIT:
                raise ConnectionLost("Connection cannot keep up")
            self._outgoing.append(frame)
            self._queued += len(frame)

    def poll(self):
        try:
            if self.connecting:
                _, writable, failed = select.select([], [self.socket], [self.socket], 0)
                if not (writable or failed):
                    if monotonic() - self.last_received > 5:
                        raise ConnectionLost("Connection timed out")
                    return []
                if self.socket.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR):
                    raise ConnectionLost("Could not connect to the host")
                self.connecting = False
            self.flush()
            return self._receive()
        except (OSError, ValueError, RecursionError) as error:
            raise ConnectionLost(str(error)) from error

    def flush(self):
        if self.connecting:
            return
        if not self._outgoing and self._snapshot is not None:
            self._outgoing.append(self._snapshot)
            self._queued += len(self._snapshot)
            self._snapshot = None
        while self._outgoing:
            frame = self._outgoing[0]
            try:
                written = self.socket.send(memoryview(frame)[self._offset:])
            except BlockingIOError:
                return
            if not written:
                raise ConnectionLost("Connection closed")
            self.last_sent = monotonic()
            self._queued -= written
            self._offset += written
            if self._offset == len(frame):
                self._outgoing.popleft()
                self._offset = 0

    def _receive(self):
        messages = []
        # Bound work per tick and drain even when several frames share one TCP read.
        for _ in range(32):
            try:
                data = self.socket.recv(65536)
            except BlockingIOError:
                break
            if not data:
                if messages:
                    break
                raise ConnectionLost("The other player disconnected")
            self._incoming.extend(data)
            consumed = 0
            while len(self._incoming) - consumed >= _HEADER.size:
                (size,) = _HEADER.unpack_from(self._incoming, consumed)
                if not 0 < size <= self.incoming_limit:
                    raise ConnectionLost("Invalid network message size")
                start = consumed + _HEADER.size
                end = start + size
                if end > len(self._incoming):
                    break
                message = json.loads(self._incoming[start:end], parse_constant=_reject_constant,
                                     parse_float=_finite_float)
                if not isinstance(message, dict) or message.get("v") != PROTOCOL:
                    raise ConnectionLost("Incompatible game version")
                if not isinstance(message.get("type"), str):
                    raise ConnectionLost("Invalid network message")
                messages.append((message["type"], message.get("data")))
                consumed = end
            del self._incoming[:consumed]
            self.last_received = monotonic()
            if len(messages) >= 128:
                break
        return messages

    def close(self):
        self.socket.close()


def _reject_constant(_):
    raise ValueError("Non-finite network number")

def _finite_float(value):
    number = float(value)
    if not isfinite(number):
        raise ValueError("Non-finite network number")
    return number
