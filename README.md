# MapSite — Mapa Central Colaborativo de Minecraft

Site onde jogadores de um mesmo servidor de Minecraft enviam os tiles do **JourneyMap**
(a pasta de mapa que o mod gera enquanto você explora) e o servidor **funde tudo em um
único mapa central compartilhado**. Cada jogador contribui com as áreas que explorou e,
juntos, montam um mapa completo do servidor — com um sistema colaborativo de **waypoints**
(marcadores de locais importantes).

---

## Visão geral

- Cada jogador abre o site, seleciona a pasta `DIM0/day` do seu JourneyMap e envia.
- O servidor recebe os tiles (imagens `512×512`) e os **mescla** com o que já existe.
- Todos veem o mesmo mapa central, com pan/zoom, e podem criar marcadores de lugares.

Hoje o mapa já tem **944 tiles (~95 MB)** e **23 waypoints** reais cadastrados (bases,
ruínas, vilas das facções etc.).

---

## Arquitetura

**Stack:** Flask (Python) + Pillow no back-end; HTML/CSS/JavaScript puro (vanilla) no
front-end. Exposição pública via túnel **cloudflared**.

```
Jogador (navegador)                    Servidor (Flask)
─────────────────────                  ──────────────────────────
seleciona pasta DIM0/day  ── POST ──▶  /upload
                                        └─ para cada PNG x,y.png:
                                           - se já existe: funde (alpha_composite)
                                           - se não: salva direto
                                        em static/tiles/

carrega o mapa            ── GET ───▶  /tiles_list  (lista os PNGs)
                          ◀───────────  renderiza os tiles na tela

cria/apaga marcador       ─ POST/DEL ▶ /waypoints  (CRUD em waypoints.json)
```

### Back-end — `app.py`
| Rota | Método | O que faz |
|------|--------|-----------|
| `/` | GET | Serve `index.html` |
| `/tiles_list` | GET | Retorna a lista de `.png` em `static/tiles` |
| `/upload` | POST | Recebe vários PNGs; funde com o tile existente de mesmo nome (`alpha_composite`, novo por cima) ou salva novo |
| `/waypoints` | GET / POST / DELETE | Lê, cria e apaga marcadores em `static/waypoints.json` |

Roda com `debug=True` em `0.0.0.0:5000`.

### Front-end — `index.html`
- **Visualizador próprio:** renderiza todos os tiles como `<img>` posicionados em
  absoluto dentro de uma `div`, usando `transform: translate/scale` para pan e zoom
  (arrastar com o mouse, roda do mouse e botões `+`/`-`).
- **Upload por pasta:** usa `webkitdirectory`, filtra apenas arquivos dentro de `/day/`,
  com barra de progresso (`XMLHttpRequest`).
- **Waypoints:** duplo-clique cria um marcador (converte pixel da tela → coordenada de
  bloco do jogo); botão direito apaga. Os pinos usam escala inversa para manter o tamanho
  constante em qualquer zoom.

---

## Como rodar

Pré-requisitos: Python 3 e as dependências:

```bash
pip install flask pillow
python app.py
```

Acesse `http://localhost:5000`.

Para expor para os amigos sem abrir porta no roteador, usa-se o **cloudflared** (túnel).
O `config.yml` guarda a configuração do túnel (hoje está vazio) e o binário `cloudflared`
não está mais versionado.

---

## Estrutura de dados e convenções

```
MapSite/
├── app.py                  # servidor Flask
├── index.html              # interface (servida como template)
├── config.yml              # config do túnel cloudflared
└── static/
    ├── tiles/              # os mapas mesclados: um PNG por região
    │   ├── -1,-1.png
    │   ├── 0,0.png
    │   └── ...             # nome = "X,Y.png" (coordenada da região)
    └── waypoints.json      # lista de marcadores
```

**Coordenadas:**
- O nome do tile (`X,Y.png`) é a coordenada da **região** do mapa.
- A conversão para coordenada de **bloco** do jogo é `coordenada × 512`.
- Os waypoints guardam a coordenada de bloco diretamente:

```json
{ "nome": "Concordium", "blockX": -38, "blockZ": 1654 }
```

---

## Possíveis melhorias

> Prioridade atual: **lógica de fusão dos mapas**. Público-alvo: **amigos / servidor
> privado e confiável** (segurança em modo leve, foco em recursos e usabilidade).

### ★ Lógica de fusão dos mapas — foco principal

Hoje a fusão usa `Image.alpha_composite(base, novo)`: o upload **novo vence pixel a pixel**
onde for opaco e, onde o novo é transparente (chunk não explorado por aquele jogador), o
mapa antigo é preservado. Na prática isso faz a **união** das áreas exploradas — o que é
bom — mas na **sobreposição é sempre "o último que enviou vence"**, sem nenhuma noção de
qual versão está mais atualizada no jogo.

**Risco concreto:** um jogador com mapa desatualizado pode **apagar construções novas** de
outro só por ter enviado depois.

Opções para evoluir:

| Opção | Comportamento | Prós / Contras |
|-------|---------------|----------------|
| **A — Preservar existente** | Só preenche onde o mapa atual está vazio (transparente); o que já existe nunca é sobrescrito | + Nunca perde o primeiro mapeamento. − Nunca recebe atualizações (construções novas não aparecem) |
| **B — Último vence** *(atual)* | O upload mais recente sobrescreve a sobreposição | + Simples. − Sem controle de frescor; dados velhos podem apagar novos |
| **C — Frescor por região** ⭐ | Guardar metadados por tile (quando/quem enviou) e deixar o **mais recente vencer**, com opção de override manual | + Atualiza de forma justa e rastreável. − Mais complexo (precisa de um índice de metadados) |

**Recomendada: Opção C.** Mantém o melhor dos dois mundos — a união das explorações e
atualização baseada em quem tem o dado mais novo — e abre caminho para mostrar "última
atualização" e "contribuído por" no mapa.

**Robustez da fusão (independente da opção):**
- Validar que os tiles têm o **mesmo tamanho** antes de compor (`alpha_composite` quebra
  com tamanhos diferentes).
- Ignorar uploads **totalmente transparentes** (não agregam nada).
- Tornar a escrita do tile **atômica** (salvar em arquivo temporário e renomear) para não
  corromper a imagem se dois jogadores enviarem ao mesmo tempo.

### Performance / escala
- Renderizar 944+ `<img>` de uma vez **não escala** — conforme o mapa cresce, a página
  trava. Migrar o visualizador para **Leaflet com `CRS.Simple`** + camada de tiles:
  carrega só os tiles visíveis, zoom por níveis, pan suave e **suporte a toque/pinça** de
  graça (bom para celular).
- Gerar uma **pirâmide de zoom** (versões reduzidas dos tiles) para uma visão geral leve.

### Segurança / robustez (modo leve — grupo confiável)
- Rodar com `debug=False` e servir via WSGI de produção (`waitress` no Windows ou
  `gunicorn`) em vez do servidor de desenvolvimento.
- **Senha/whitelist simples** do servidor para liberar upload e exclusão de waypoints —
  suficiente para um grupo privado.
- Validar o nome do arquivo contra o padrão `-?\d+,-?\d+\.png` e o tamanho (mais por
  robustez do que por segurança).
- Escrita **atômica** do `waypoints.json` para evitar corrupção em uso simultâneo.

### Funcionalidades (waypoints e usabilidade)
- **Editar** waypoints, e usar um **id único** em vez do nome (hoje apagar por nome remove
  *todos* os marcadores com aquele nome).
- Ícones, cores e **categorias** (base, ruína, vila, dungeon...).
- **Painel lateral** com lista + busca de marcadores; clicar centraliza no mapa.
- Mostrar a **coordenada do cursor** e botão de **compartilhar posição** (link).
- Suporte a **múltiplas dimensões** (Overworld / Nether / End) — hoje só `DIM0`.
- **Atribuição:** registrar quem enviou/atualizou cada região; histórico e undo.

### Engenharia / repositório
- Criar `requirements.txt` (flask, pillow) e `.gitignore` — hoje os 95 MB de tiles e um
  binário (`cloudflared.exe`) foram versionados, inchando o repositório.
- Documentar o fluxo de deploy com cloudflared no próprio repositório.

---

## Roadmap sugerido (ordem)

1. **Robustez da fusão** (validações + escrita atômica) — rápido e elimina riscos imediatos.
2. **Opção C de fusão** (metadados de frescor por região) — o foco principal.
3. **Higiene do repo** (`requirements.txt`, `.gitignore`) — barato e organiza o projeto.
4. **Migração para Leaflet** — destrava escala e mobilidade.
5. **Melhorias de waypoints** (id único, edição, categorias, busca).
6. **Multi-dimensão e atribuição** — recursos maiores, depois da base sólida.
