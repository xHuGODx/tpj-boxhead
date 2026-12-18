# Arquitetura e padrões de desenho

## Ciclo da aplicação

`App` cria a janela, o relógio e a máquina de estados. Recebe os eventos SDL,
encaminha eventos para o estado atual, atualiza e desenha. Fecha o SDL mesmo
quando há uma exceção. Não contém regras de combate.

`State` define `enter`, `exit`, `handle_event`, `update(dt)` e `draw(surface)`.
Só `StateMachine` substitui o estado atual, executando `exit` antes de `enter`.
O mesmo objeto não volta a entrar ao pedir uma transição para si próprio.
As transições são imediatas. Pausa e seleção guardam uma referência à partida e
desenham a sua vista enquanto tratam do próprio input.

Menu, partida, pausa, game over, loja e seleção estão implementados. Apenas o estado
ativo recebe input e update; pausa e seleção desenham a partida sem a atualizar.
O passo é variável, em segundos, limitado a 100 ms. O relógio continua a ser lido
durante a pausa para não acumular um delta ao retomar.

## Organização e dependências

```mermaid
flowchart TD
    App[App] --> FSM[StateMachine]
    FSM --> Screens[Ecrãs]
    Screens --> Match[Match]
    Screens --> Coop[CoopSession]
    Screens --> View[MatchView]
    App --> Profile[Perfil e loja]
    Coop --> Match
    Coop --> Transport[Transporte TCP]
    Coop --> Replica[ReplicaMatch]
    Match --> Game[Armas, inimigos, colisões, mapas e augments]
    Match --> Core[Comandos e eventos]
    View -. lê .-> Match
    View -. lê .-> Replica
    View --> Rendering[Câmara, HUD, sprites e áudio]
    Profile --> Storage[Persistência JSON]
```

- `screens/` traduz input de Pygame e encaminha transições. `game/match.py` recebe
  a direção e a intenção de disparar. `Match.step` cria um `Move` e passa o botão de
  disparo a `fire_held`. O modo a solo e o host cooperativo usam o mesmo ciclo.
- `game/` agrupa regras por funcionalidade. `RunPlayer` reúne a progressão e os
  efeitos de cada jogador da partida. A geometria usa `pygame.Vector2` e `Rect`.
- `rendering/` reúne câmara, HUD, painéis e sprites em torno de `MatchView`. A
  vista lê o estado disponível e atualiza os seus próprios efeitos e animações.
- `network/coop.py` gere o ciclo da sessão e troca mensagens pelo transporte TCP.
  O host avança `Match` e publica snapshots. `replication.py` atualiza `ReplicaMatch`
  no convidado, com os dados de que a vista precisa. O ecrã trata do input, das
  cartas e do desenho.

## Como defender a estrutura

As pastas dentro de `game/` seguem as funcionalidades. Quem mexe numa arma encontra
no mesmo sítio a definição, o estado das munições e o código do disparo. A separação
entre `game/`, `screens/`, `rendering/` e `network/` acompanha motivos diferentes
para mudar. Trocar uma tecla é uma alteração de input. Mudar a cadência é uma
alteração de combate. Mudar o aspeto do tiro é uma alteração visual.

| Decisão | Justificação que se consegue mostrar no código |
| --- | --- |
| **Baixo acoplamento entre ecrãs e simulação** | `PlayingState.update` e `HostMatch.advance` chamam `Match.step`. O host pode avançar a partida sem criar um ecrã. O convidado recebe `ReplicaMatch`, que fornece à `MatchView` os dados para desenhar. |
| **Coesão e responsabilidade no `Arsenal`** | Seleção, desbloqueios, munições e cooldowns são estado das armas daquele jogador. `WeaponDef` tem os valores base partilhados. Dois jogadores com a mesma pistola podem disparar em instantes diferentes porque cada um tem o seu `Arsenal`. |
| **Colisões partilhadas** | `game/collisions/geometry.py` calcula contactos entre formas. `terrain.py` aplica essa geometria ao mapa. Navegação e movimento consultam o mesmo terreno, e os projéteis reutilizam as consultas de impacto com obstáculos. |
| **Máquinas de estados com ciclos próprios** | `StateMachine` controla a aplicação, da partida à pausa. `Enemy.change_state` controla as transições de um inimigo, da perseguição ao ataque e à recuperação. Um exemplo mostra quem recebe input. O outro mostra como muda o comportamento de uma entidade ao longo de um ataque. |
| **Partida como coordenadora** | `Match` define a ordem do tick e coordena as regras que interagem no mesmo instante. Armas, inimigos e rondas conservam as suas regras nos próprios módulos. Manter a sequência num ponto ajuda a seguir o que acontece quando o último inimigo morre e há uma recompensa de ronda. |

Para uma demonstração curta, sigam a tecla Espaço desde `screens/controls.py`
até `Match.step`. Mostrem onde o `Arsenal` valida a cadência e consome munição.
Depois abram `HostMatch.advance` para mostrar que a mesma simulação recebe os
comandos dos dois jogadores. A mudança de ecrã ao pausar dá um exemplo visível
da FSM da aplicação.

## Relação com a cadeira

Foram consultados os PDFs locais: `Presentation3` (OOP), `Presentation4 - Patterns`,
`Presentation5 - FSM`, `Presentation6 - Collisions`, `Presentation7 - Event Driven
Programming`, `Presentation9 - Game Engines` e `Presentation10 - AI`; também o
Snake em `alua1` e os módulos `fsm.py`/`collisions.py` do exemplo das formigas.
Os materiais da cadeira não são copiados para este repositório.

| Padrão/técnica | Problema concreto | Situação |
| --- | --- | --- |
| Game Loop | Separar eventos, atualização e desenho. | Implementado em `App`. |
| State / FSM | Trocar comportamento por estado e centralizar transições. | Implementado nos ecrãs e IA; rondas usam estados enumerados. |
| Command | Representar a intenção de movimento sem depender das teclas. | O pedido `Move` contém a direção que `Player.apply` interpreta. |
| Update Method | Atualizar entidades com contrato uniforme e tempo explícito. | Implementado na partida e nas entidades. |
| Observer + Event Queue | Comunicar mortes e mudanças de ronda aos componentes interessados. | `RunStats` contabiliza abates e moedas. Cada `Progression` calcula o XP individual. |
| Component | Combinar vida, arma e efeitos sem uma hierarquia para cada combinação de augments. | Composição de atributos e comportamentos; sem framework ECS. |
| Type Object | Separar a definição de arma/inimigo/augment do estado de cada instância. | Definições de armas, inimigos e augments implementadas. |
| Flyweight | Partilhar definições e assets imutáveis entre muitos inimigos. | Frames partilhados; vida, cooldown e animação são por instância. |
| Broad/narrow phase | Reduzir pares candidatos e confirmar contacto pela geometria apropriada. | Grelha, geometria varrida e vizinhança de chunks implementadas. |

Não é necessário implementar todos os padrões dos slides. Prototype, Singleton,
Service Locator e Bytecode não têm, neste momento, um problema que justifique a
sua introdução. Uma fábrica simples de entidades pode ser útil sem constituir
o padrão Factory Method. Composição de efeitos não deve ser automaticamente
descrita como Decorator se não implementar esse contrato.

## Fluxo de uma morte

1. O combate reduz a vida a zero e marca a morte uma única vez.
2. Publica `EnemyKilled` com XP, moedas e os indicadores de boss e inimigo prismático.
   `AmmoDrops` sorteia uma caixa na posição da morte.
3. Na fase `CLEARING`, o diretor publica `RoundCompleted` quando já não há inimigos vivos.
4. No fim do passo, `Match.step` despacha a fila. Os subscritores atribuem XP e moeda.
5. `Progression.add_xp` enfileira diretamente uma escolha por nível ganho. Cada
   participante recebe a recompensa de ronda para a sua arma equipada.
6. A morte do jogador tem prioridade sobre abrir uma seleção de augments.

Eventos produzidos durante o despacho ficam para a geração seguinte do mesmo
despacho, com limite de profundidade. Efeitos em cadeia têm limites próprios.
Subscritores da partida deixam de existir ao sair; repetir partidas não duplica recompensas.

## Estados em solo

```mermaid
stateDiagram-v2
    [*] --> Menu
    Menu --> MapSelect: jogar
    MapSelect --> Playing: confirmar mapa
    MapSelect --> Menu: voltar
    Menu --> Shop: abrir loja
    Shop --> Menu: voltar
    Playing --> Paused: Esc
    Paused --> Playing: continuar
    Paused --> Menu: abandonar
    Playing --> AugmentSelection: nível ganho ou ronda concluída
    AugmentSelection --> AugmentSelection: escolher / há escolhas pendentes
    AugmentSelection --> Playing: escolher / sem escolhas pendentes
    Playing --> GameOver: jogador morreu
    GameOver --> Playing: repetir com nova partida
    GameOver --> Menu: voltar
```

A pausa e a seleção preservam a mesma partida através da referência ao ecrã de
jogo. As fases de ronda (`Intermission`, `Spawning`, `Clearing`) e a FSM dos
inimigos funcionam independentemente da máquina de estados da aplicação.

## Invariantes a validar

- Desenhar não altera o mundo; pausa e escolhas não avançam os seus relógios.
- Uma morte só recompensa uma vez; uma ronda só termina após esgotar o orçamento e os vivos.
- Uma bala normal atinge no máximo um alvo; efeitos de penetração/ricochete têm regras próprias.
- Atributos derivados partem sempre da base + perfil + augments atuais.
- Descartar uma partida elimina efeitos e subscrições dessa partida.
- O mapa infinito mantém memória e entidades ativas limitadas à área relevante.
- O perfil é validado e gravado atomicamente; uma falha de leitura não destrói o ficheiro original.

Estes contratos orientam a implementação e a verificação manual durante o jogo.
Os algoritmos específicos ficam a cargo das issues e devem ser escolhidos segundo
as formas e necessidades reais; GJK é uma
opção para formas convexas, não uma obrigação para todas as colisões.


## Colisões, eventos, resultados e sprites

- `game/collisions/geometry.py` inclui tangência nos contactos e separa deteção de resposta.
  Projéteis usam percurso varrido com o seu raio: círculo/círculo e soma de Minkowski
  com faixas/cantos circulares para AABBs. Movimento, navegação e projéteis usam
  as consultas de terreno do mesmo pacote.
- `Match` coordena a simulação. Eventos são publicados durante o tick e despachados
  por gerações depois dele; eventos produzidos no despacho são processados na geração
  seguinte, no mesmo despacho, com limite de 32 gerações. `PlayerDied` é emitido uma
  vez. `Match` e `RunStats` subscrevem o mesmo evento `RoundCompleted`.
- `RunResult` é um snapshot imutável com UUID, motivo (death/abandoned/quit), ronda,
  mortes, nível, XP efetivo total, moeda e tempo de simulação. `Match.finish()` é
  idempotente e devolve sempre o primeiro resultado. A morte tem prioridade sobre
  abrir uma seleção de augments.
- `ProfileStore.commit()` guarda uma cópia antes de publicar o estado em memória.
  Compras usam esse caminho; recompensas guardam também os IDs das partidas creditadas.
  Se a escrita falhar, os resultados ficam pendentes na aplicação, com aviso e nova
  tentativa no menu, nova partida e saída. Se o processo terminar sem nunca conseguir
  escrever, as recompensas pendentes em memória não sobrevivem ao reinício.
- `rendering/hud.py` lê os modelos sem os alterar. `SpritePainter` prepara frames e
  cacheia transformações; os assets do bundle e o manifest também acompanham o wheel.
  O catálogo partilha os frames carregados pelos adaptadores.


## Armas, rondas e escolha de augments

`Match.fire_held` usa `Arsenal.held_shots` e `Player.try_fire` para o disparo contínuo.
`Arsenal` guarda a seleção, as munições e os cooldowns de cada jogador.
`WeaponDef` define a cadência base, a reserva inicial, a capacidade e o abastecimento.
Cada jogador escolhe uma arma para a partida. A Dev Arena permite trocar de arma
e funciona sem rondas.

`AmmoDrops` gere sorteio, limite de ativos, duração e recolha de caixas através
da geometria partilhada. Em ambos os modos, só jogadores vivos recolhem caixas
e todos os arsenais da equipa recebem munições. `MatchView` desenha as caixas.
`Match` coordena a atualização dos componentes da partida.

`Match` subscreve `RoundStarted` e `RoundCompleted` pelo mesmo ciclo de entrada/saída
dos outros observadores. Ao iniciar uma ronda, `Match` tenta reanimar o parceiro
caído em co-op. Ao concluir uma ronda, `RoundDirector` publica apenas o número
da ronda. `Match._on_round_completed` consulta a arma de cada participante e
chama `Progression.reward_round`. A fila guarda o número da ronda e a arma
na escolha individual. A mesma regra serve o modo a solo e o cooperativo.

`RoundDirector` gere orçamento e fases. `Match.can_spawn_at` verifica geometria e
ocupação. Um spawn adiado não consome orçamento. As curvas e limites de carga estão
em `RoundConfig`; o número de rondas é independente do limite de ativos/orçamento.

O catálogo valida IDs, alvos, efeitos, limites e grafo de dependências. `RunPlayer`
conserva a oferta imutável até à escolha, verifica se o augment pertence à oferta
e recalcula modificadores através dos módulos de inventário e efeitos. O ecrã
das cartas gere foco, teclas mantidas, confirmação única e pausa.


## Terreno, navegação e IA

`MapDefinition` é configuração partilhada; `Terrain` fornece a instância finita e
`InfiniteTerrain` acrescenta o estado de carga. `Chunk` guarda dados geométricos e
visuais determinísticos, sem entidades ou Pygame Surfaces. O mundo atualiza a
vizinhança antes de simular inimigos/projéteis e preserva inimigos distantes através
de recolocação, sem emitir mortes ou alterar o orçamento.

`Navigator` decide direções a partir do terreno e geometria. O inimigo recebe a
direção e linha de visão como dados, mantendo a FSM independente do mundo. A* tem
limite de exploração, orçamento de novos planos e caches que são limpas quando
muda a vizinhança. Caches de atores são removidas ao morrerem.

`Enemy.change_state` centraliza exit/enter. Chase, Attack, Prepare, RangedAttack,
Recovery e Dead em `enemies/states.py` representam os comportamentos. Vida e
escalas são por instância. `enemies/definitions.py` guarda tipos imutáveis.
Ao morrer, o inimigo sai da lista
ativa/grelha e passa temporariamente a `corpses`, só para desenhar a animação.
`MapSelectState` conhece definições e callbacks. A App guarda o mapa escolhido e
inicia um `Match` novo com a respetiva definição de terreno.
