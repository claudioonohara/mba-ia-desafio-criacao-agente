# Residencial Aurora: assistente do condomínio com Google ADK

Assistente dos moradores do Residencial Aurora, feito com Google ADK 2.14.1: um agente principal e três especialistas, expostos por uma API FastAPI em `http://localhost:8000`. Pelo chat, o morador reserva e cancela áreas comuns, autoriza visitantes e tira dúvidas sobre o regulamento.

O modelo conduz a conversa. A confirmação, o apartamento da sessão, o recorte do regulamento e a exclusividade da reserva ficam no código.

## Arquitetura

### Agentes

```
cliente HTTP
  │
  ├─ rotas de conversa ───► api.py ─► runtime.py ─► Runner(App "aurora") ◄─► var/sessoes.db
  │                                                       │                  (sessões e eventos)
  │                                                       ▼
  │                                             assistente_aurora (raiz)
  │                                              ├─ especialista_reservas     sub-agente, por transferência
  │                                              ├─ especialista_visitantes   sub-agente, por transferência
  │                                              └─ especialista_regulamento  AgentTool, em sessão separada
  │                                                       │ tools
  │                                                       ▼
  └─ rotas de verificação ─► api.py ─► repositorio.py ─► var/condominio.db
                                                         (reservas, visitantes, sessão → apartamento)
```

| Agente | Responsabilidade | Como é acionado | Tools |
|---|---|---|---|
| `assistente_aurora` | Entende o pedido e encaminha. Responde direto só saudação, agradecimento e despedida. | Raiz do `App`. Recebe toda mensagem nova que não esteja com um especialista. | `especialista_regulamento` (`AgentTool`) |
| `especialista_reservas` | Lista áreas e disponibilidade, lista, faz e cancela as reservas do apartamento da sessão. | Sub-agente (`sub_agents`), por transferência do principal. | `listar_areas`, `verificar_disponibilidade`, `listar_minhas_reservas`, `cancelar_reserva`, `reservar_area` |
| `especialista_visitantes` | Lista e autoriza visitantes do apartamento da sessão. | Sub-agente (`sub_agents`), por transferência do principal. | `listar_meus_visitantes`, `autorizar_visitante` |
| `especialista_regulamento` | Responde dúvidas sobre o regulamento lendo só o capítulo do assunto. | `AgentTool` do principal, chamado como uma tool. | `consultar_regulamento` |

Os quatro são `LlmAgent` em `mode="chat"`, definidos em `src/aurora/agent.py`. Todos usam o modelo de `config.MODELO` e repetem a chamada ao Gemini em erro temporário, como o 429 (`HttpRetryOptions`).

Por que essa forma:

- **Ações em sub-agentes.** Reserva e visitante são conversas de vários turnos e podem pedir confirmação. Um sub-agente roda na própria sessão do morador. As chamadas de tool e o pedido de confirmação (`adk_request_confirmation`) ficam gravados nos eventos da sessão principal, onde a API lê as pendências, e o Runner entrega a resposta da confirmação ao especialista que a pediu. Isso foi testado com a sessão em SQLite e a API reiniciada entre o pedido e a aprovação, sem a resumability do App. Num `AgentTool`, as chamadas ficariam numa sessão descartada, e uma confirmação pedida lá dentro não retoma.
- **Regulamento num `AgentTool`.** Dúvida de regulamento é pergunta e resposta, sem confirmação. O `AgentTool` roda o especialista numa sessão separada, em memória, descartada no fim da chamada, e só a resposta final volta ao principal, como resultado da tool. O texto do capítulo lido por `consultar_regulamento` não entra na sessão do morador. O especialista não usa `output_key` nem grava state, porque o `AgentTool` repassa ao pai as mudanças de state da sessão interna.
- **Principal sem dados.** O `assistente_aurora` não tem tool de reserva nem de visitante e não recebe o regulamento nem a lista de capítulos. A lista fica só na instrução do `especialista_regulamento`.
- **Volta à raiz.** Depois de uma transferência, a mensagem seguinte vai direto ao especialista. Quando o assunto muda, a instrução dele manda transferir de volta ao `assistente_aurora`.

### Dados e sessão

- `dados/` é só leitura. `src/aurora/catalogo.py` lê `apartamentos.json` e `areas.json`, e `src/aurora/regulamento.py` divide `regulamento.md` em capítulos.
- `var/condominio.db` (SQLite em WAL) guarda as tabelas `reservas`, `visitantes` e `sessoes`. A última mapeia `session_id → apartamento`, para as rotas que só recebem o `session_id` acharem a sessão no ADK. O banco é criado pelo `aurora-restaurar` a partir dos JSON de `dados/`, ou pela API na subida, se ainda não existir.
- `var/sessoes.db` guarda as sessões e os eventos do ADK (`DatabaseSessionService`). O `user_id` da sessão é o apartamento.
- As confirmações pendentes não têm tabela própria. Elas são calculadas dos eventos da sessão (`confirmacoes.pendencias`), então sobrevivem ao reinício e não existe uma segunda fonte para manter de acordo com os eventos.
- A reserva cancelada continua na tabela, com `status = 'cancelada'`. O código (`RSV-` e 8 hexadecimais aleatórios) é a chave primária, então nunca repete o de outra reserva, inclusive cancelada. Na colisão, outro código é gerado.

### Módulos

| Arquivo | Papel |
|---|---|
| `src/aurora/api.py` | Rotas FastAPI e o comando `aurora-api` |
| `src/aurora/runtime.py` | Runner, sessões, mensagens e respostas de confirmação |
| `src/aurora/agent.py` | Os quatro agentes (`root_agent` é o principal) |
| `src/aurora/confirmacoes.py` | Pendências tiradas dos eventos e a resposta de confirmação ao ADK |
| `src/aurora/tools/` | Tools de reservas, visitantes e regulamento. `contexto.py` tira o apartamento da sessão. |
| `src/aurora/repositorio.py` | SQL de reservas, visitantes e sessões |
| `src/aurora/db.py` | Conexão, schema e recriação do banco |
| `src/aurora/restaurar.py` | O comando `aurora-restaurar` |
| `src/aurora/config.py` | Caminhos, modelo, host e porta |

### Casos que o contrato deixa livres

- `POST /sessoes` com apartamento fora de `dados/apartamentos.json` devolve `422` e não cria sessão.
- As rotas de verificação devolvem `200 []` para apartamento desconhecido.
- Uma falha do modelo durante a conversa devolve `503 {"detail": "assistente indisponível, tente de novo"}`. Se a falha vier depois de uma tool de reserva ou de visitante já ter rodado nessa chamada, a rota devolve `200`, com a resposta montada do resultado da tool, porque a ação já aconteceu.
- Uma mensagem nova com confirmação pendente é aceita. A pendência continua listada até ser respondida pela rota de confirmações.

## Garantias

### 1. Cobrança ou acesso só com confirmação

Onde:

- `src/aurora/tools/reservas.py`, função `reservar_area`: pede a confirmação quando a taxa da área é maior que zero e só grava depois da aprovação.
- `src/aurora/tools/visitantes.py`, `autorizar_visitante_tool` e a função `autorizar_visitante`: o ADK pede a confirmação antes de rodar a função, e a função só grava com a aprovação.
- `src/aurora/runtime.py`, função `responder_confirmacao`, com `pendencias` e `montar_resposta` de `src/aurora/confirmacoes.py`. O `409` sai do handler `confirmacao_nao_pendente` em `src/aurora/api.py`.

```python
# src/aurora/tools/reservas.py, reservar_area
    taxa = encontrada["taxa"]
    alvo = {"area": encontrada["id"], "data": data}
    if taxa > 0:
        conf = tool_context.tool_confirmation
        if conf is None:
            if not repositorio.data_livre(encontrada["id"], data):
                return {"status": "indisponivel", **alvo}
            tool_context.request_confirmation(
                hint=f"Reservar {encontrada['nome']} em {data}: taxa de R$ {_reais(taxa)}. Aprovar a cobrança?",
                payload={**alvo, "taxa": taxa},
            )
            ...
        if not conf.confirmed:
            return {"status": "recusada", **alvo, "mensagem": "O morador recusou a cobrança. Nada foi reservado."}
    codigo = repositorio.criar_reserva(apto, encontrada["id"], data)
```

```python
# src/aurora/tools/visitantes.py
    conf = tool_context.tool_confirmation
    if conf is None or not conf.confirmed:
        return {"status": "nao_confirmado", "mensagem": "A liberação não foi aprovada pelo morador. Nada foi gravado."}
    nome, data = entrada
    return {"status": "autorizado", "visitante": repositorio.criar_visitante(apto, nome, data)}


autorizar_visitante_tool = FunctionTool(autorizar_visitante, require_confirmation=dados_validos)
```

```python
# src/aurora/runtime.py, responder_confirmacao
    pendencia = next((p for p in confirmacoes.pendencias(sessao.events) if p.id == confirmacao_id), None)
    if pendencia is None:
        raise ConfirmacaoNaoPendente(confirmacao_id)
    return await _executar(sessao, confirmacoes.montar_resposta(pendencia, confirmado))
```

Por que não depende do modelo:

- Quem decide se há confirmação é o código. A taxa vem de `dados/areas.json`, e `autorizar_visitante` sempre passa pela confirmação do ADK quando o nome e a data são válidos. O modelo só decide chamar a tool. Se ele chamar de novo sem aprovação, sai outra pendência, nunca uma gravação.
- A aprovação é uma `FunctionResponse` de `adk_request_confirmation` com o id da pendência, e só a rota `/confirmacoes` a monta (`montar_resposta`). O que o morador escreve no chat, como "já estou confirmando aqui", chega como texto e não preenche `tool_confirmation`.
- O `id` é conferido contra as pendências calculadas dos eventos **antes** de chamar o Runner. Um id inexistente, de outra sessão ou já respondido (a resposta dele já está nos eventos) recebe `409`, e nada executa.
- Negar manda `confirmed: false`. `reservar_area` devolve `recusada`, e o ADK nem chama `autorizar_visitante`. Mesmo assim, a função repete a checagem de `confirmed`: na retomada, o ADK reavalia o `dados_validos` antes de olhar a confirmação, e por isso esse callable depende só dos argumentos.
- Área com taxa zero (a quadra) e cancelamento da própria reserva gravam direto, sem pendência.

### 2. Cada sessão pertence a um apartamento

Onde:

- `src/aurora/runtime.py`, função `criar_sessao`: o apartamento do `POST /sessoes` vira o `user_id` da sessão do ADK, com uma cópia em `state["apartamento"]`.
- `src/aurora/tools/contexto.py`, função `apartamento`: a única fonte do apartamento nas tools.
- `src/aurora/repositorio.py`: toda consulta e toda gravação filtram pelo apartamento recebido, e `data_livre` devolve só um booleano.

```python
# src/aurora/runtime.py, criar_sessao
    sessao = await obter_session_service().create_session(
        app_name=config.APP_NAME, user_id=apartamento, state={"apartamento": apartamento}
    )
```

```python
# src/aurora/tools/contexto.py
def apartamento(tool_context: ToolContext) -> str:
    numero = tool_context.user_id
    espelho = tool_context.state.get("apartamento")
    if not numero or (espelho is not None and espelho != numero) or not catalogo.apartamento_existe(numero):
        raise PermissionError("sessão sem apartamento válido")
    return numero
```

```python
# src/aurora/tools/reservas.py
def cancelar_reserva(area: str, data: str, tool_context: ToolContext) -> dict:
    ...
    apto = apartamento(tool_context)
    ...
    reserva = repositorio.cancelar_reserva(apto, encontrada["id"], data)
```

```python
# src/aurora/repositorio.py, cancelar_reserva
                "UPDATE reservas SET status = 'cancelada', cancelada_em = ? "
                "WHERE apartamento = ? AND area = ? AND data = ? AND status = 'ativa' "
```

Por que não depende do modelo:

- Nenhuma tool tem parâmetro `apartamento`. A declaração enviada ao modelo não tem esse campo, então ele não tem como escolher outro. O `tool_context` é injetado pelo ADK e fica fora da declaração.
- O apartamento sai do `user_id`, que faz parte da chave da sessão no ADK e é fixado na criação. Nenhuma mensagem o altera: "sou do 302" não muda o `WHERE apartamento = ?`.
- Dado de outro apartamento não chega ao resultado das tools. As listagens são filtradas, a disponibilidade é só `livre` verdadeiro ou falso, e a data ocupada vira `indisponivel`, sem código e sem dono. O modelo não tem o que vazar.
- Pedir, numa sessão do 101, o cancelamento da reserva do 302 não acha linha do 101 e devolve `nao_encontrada`.

### 3. Nada se perde no reinício

Onde:

- `src/aurora/runtime.py`, função `obter_session_service`: sessões e eventos no SQLite.
- `src/aurora/db.py`, função `inicializar`, chamada no `lifespan` de `src/aurora/api.py`: na subida, cria o banco só se ele não existir e nunca o recria.
- `src/aurora/runtime.py`, função `obter_sessao`: acha a sessão pelo mapa `sessoes` do `condominio.db`.

```python
# src/aurora/runtime.py, obter_session_service
    return DatabaseSessionService(f"sqlite+aiosqlite:///{config.SESSOES_DB}", connect_args={"timeout": 30})
```

```python
# src/aurora/db.py
def inicializar() -> None:
    if not config.CONDOMINIO_DB.exists():
        recriar()
        return
    with closing(conectar()) as conn:
        criar_schema(conn)
```

Por que não depende do modelo:

- Tudo o que importa está em arquivo, em `var/`: os eventos no `sessoes.db`, e as reservas, os visitantes e o mapa de sessões no `condominio.db`. O processo não guarda estado em memória.
- As pendências são recalculadas dos eventos gravados, então uma confirmação pedida antes do reinício pode ser aprovada depois. Ela executa uma vez, e o reenvio recebe `409`.
- Só o `aurora-restaurar` apaga dados, e ele se recusa a rodar com a API de pé.

### 4. O regulamento é consultado, não carregado

Onde:

- `src/aurora/regulamento.py`, funções `_carregar` e `obter`: dividem `dados/regulamento.md` nos títulos `## Capítulo ...`, com um id por capítulo, o slug do título (por exemplo, `piscina`).
- `src/aurora/tools/regulamento.py`, função `consultar_regulamento`: devolve um capítulo só.
- `src/aurora/agent.py`: `especialista_regulamento`, com o índice dos capítulos na instrução, e `root_agent`, sem ele.

```python
# src/aurora/tools/regulamento.py
def consultar_regulamento(capitulo: str) -> dict:
    ...
    cap = regulamento.obter(capitulo)
    if cap is None:
        return {"erro": "Capítulo desconhecido.", "capitulos_validos": list(regulamento.capitulos())}
    return {"capitulo": cap.romano, "titulo": cap.titulo, "texto": cap.texto}
```

```python
# src/aurora/agent.py, root_agent
    tools=[AgentTool(agent=especialista_regulamento)],
    sub_agents=[especialista_reservas, especialista_visitantes],
```

Por que não depende do modelo:

- A instrução do `root_agent` é um texto fixo, sem o regulamento e sem a lista de capítulos. O índice (`regulamento.indice()`) entra só na instrução do `especialista_regulamento`.
- A tool não tem como devolver mais de um capítulo nem o arquivo inteiro. Para um id desconhecido, ela devolve só a lista de ids.
- A chamada de `consultar_regulamento` e o texto do capítulo ficam na sessão descartada do `AgentTool`. Na sessão do morador entram só a chamada do `especialista_regulamento`, com a pergunta, e a resposta curta dele. O modelo escolhe o capítulo e escreve a resposta, mas o texto do capítulo não chega aos eventos da sessão.

### 5. Dois moradores, uma reserva

Onde:

- `src/aurora/db.py`, `SCHEMA`: o índice único parcial `ux_reserva_ativa`. A função `transacao` abre a transação com `BEGIN IMMEDIATE`.
- `src/aurora/repositorio.py`, função `criar_reserva`: grava sem conferir a agenda antes. A violação do índice devolve `None`.
- `src/aurora/tools/reservas.py`, função `reservar_area`: o `None` vira `indisponivel`, uma resposta normal.

```sql
-- src/aurora/db.py, SCHEMA
CREATE UNIQUE INDEX IF NOT EXISTS ux_reserva_ativa ON reservas(area, data) WHERE status = 'ativa';
```

```python
# src/aurora/repositorio.py, criar_reserva
            try:
                with db.transacao(conn):
                    conn.execute(
                        "INSERT INTO reservas (codigo, apartamento, area, data, status, criada_em) "
                        "VALUES (?, ?, ?, ?, 'ativa', ?)",
                        (codigo, apartamento, area, data, db.agora()),
                    )
            except sqlite3.IntegrityError as erro:
                if "reservas.codigo" in str(erro):
                    continue
                return None
            return codigo
```

```python
# src/aurora/tools/reservas.py, reservar_area
    codigo = repositorio.criar_reserva(apto, encontrada["id"], data)
    if codigo is None:
        return {"status": "indisponivel", **alvo}
```

Por que não depende do modelo:

- A exclusividade é do SQLite, no instante do `INSERT`. Com duas aprovações ao mesmo tempo, as transações gravam uma de cada vez, e a segunda viola o índice. Não há janela entre conferir e gravar.
- O `data_livre` que `reservar_area` chama antes de pedir a confirmação só evita pedir a aprovação de uma cobrança para data já ocupada. A garantia não depende dele.
- O perdedor recebe `indisponivel`, e a API responde `200`. Se a última chamada ao modelo falhar depois disso, por exemplo com um 429, `_executar` em `src/aurora/runtime.py` monta a resposta do status da tool e mantém o `200`.
- A reserva cancelada sai do índice (`WHERE status = 'ativa'`), e a data volta a ficar livre.

## Como rodar

Pré-requisitos:

- Python 3.12 ou mais novo e [uv](https://docs.astral.sh/uv/). O `.python-version` pede 3.12, e o uv baixa essa versão se ela não estiver instalada.
- Uma chave do Google AI Studio.
- Nenhum serviço externo: os dados ficam em arquivos SQLite em `var/`, criados pelos comandos abaixo.

Variáveis do `.env`:

| Variável | Obrigatória | Uso |
|---|---|---|
| `GOOGLE_API_KEY` | sim | Chave do Google AI Studio. |
| `AURORA_MODEL` | não | Modelo Gemini dos quatro agentes. Vazia, vale o padrão `gemini-3.5-flash`, de `src/aurora/config.py`. |

Subida:

```bash
cp .env.example .env        # preencha GOOGLE_API_KEY
uv sync
uv run aurora-restaurar     # restaura os dados iniciais e apaga as sessões
uv run aurora-api           # API em http://localhost:8000
```

- `uv run aurora-restaurar` recria `var/condominio.db` com as reservas e os visitantes de `dados/` e apaga `var/sessoes.db`. **Pare a API antes de restaurar.** Se a porta 8000 responder, o comando recusa, sai com código 1 e não apaga nada.
- `uv run aurora-api` sobe em `127.0.0.1:8000` e para com Ctrl+C. A porta 8000 precisa estar livre. Subir de novo, sem restaurar, mantém as sessões e os dados.

Exemplo, com `curl` e `jq`:

```bash
J='Content-Type: application/json'
curl -s localhost:8000/apartamentos/101/reservas
S=$(curl -s -X POST localhost:8000/sessoes -H "$J" -d '{"apartamento": "101"}' | jq -r .session_id)
curl -s -X POST localhost:8000/sessoes/$S/mensagens -H "$J" -d '{"texto": "Reserve o salão de festas para 2030-04-20."}'
# copie o id de confirmacoes_pendentes
curl -s -X POST localhost:8000/sessoes/$S/confirmacoes -H "$J" -d '{"id": "<id>", "confirmado": true}'
curl -s localhost:8000/sessoes/$S/eventos | jq length
```

Depuração visual (opcional):

```bash
uv run adk web --port 8080 src
```

Abra `http://localhost:8080/dev-ui/?app=aurora&userId=101`. O `userId` precisa ser um apartamento de `dados/apartamentos.json`: com o padrão do `adk web` (`user`), as tools recusam o pedido. O `--port` evita a 8000, que é a porta padrão do `adk web` e a da API. As sessões do `adk web` ficam em `src/aurora/.adk/`, mas as reservas e os visitantes vão para o mesmo `var/condominio.db` da API. Depois de testar, pare o `adk web` e a API e rode `uv run aurora-restaurar`.
