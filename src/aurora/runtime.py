import logging
from functools import cache

from google.adk.apps import App
from google.adk.events import Event
from google.adk.runners import Runner
from google.adk.sessions import DatabaseSessionService, Session
from google.adk.tools import FunctionTool
from google.genai import types

from aurora import catalogo, config, confirmacoes, repositorio
from aurora.agent import root_agent
from aurora.tools.reservas import TOOLS_RESERVAS
from aurora.tools.visitantes import TOOLS_VISITANTES

_log = logging.getLogger(__name__)

TOOLS_AURORA = frozenset(
    t.name if isinstance(t, FunctionTool) else t.__name__ for t in TOOLS_RESERVAS + TOOLS_VISITANTES
)


class SessaoInexistente(Exception):
    pass


class ConfirmacaoNaoPendente(Exception):
    pass


@cache
def obter_session_service() -> DatabaseSessionService:
    config.SESSOES_DB.parent.mkdir(parents=True, exist_ok=True)
    return DatabaseSessionService(f"sqlite+aiosqlite:///{config.SESSOES_DB}", connect_args={"timeout": 30})


@cache
def obter_runner() -> Runner:
    return Runner(app=App(name=config.APP_NAME, root_agent=root_agent), session_service=obter_session_service())


def reiniciar() -> None:
    obter_runner.cache_clear()
    obter_session_service.cache_clear()


async def criar_sessao(apartamento: str) -> str:
    if not catalogo.apartamento_existe(apartamento):
        raise ValueError(f"apartamento inexistente: {apartamento}")
    sessao = await obter_session_service().create_session(
        app_name=config.APP_NAME, user_id=apartamento, state={"apartamento": apartamento}
    )
    repositorio.registrar_sessao(sessao.id, apartamento)
    return sessao.id


async def obter_sessao(session_id: str) -> Session | None:
    apartamento = repositorio.apartamento_da_sessao(session_id)
    if apartamento is None:
        return None
    return await obter_session_service().get_session(
        app_name=config.APP_NAME, user_id=apartamento, session_id=session_id
    )


async def _sessao_existente(session_id: str) -> Session:
    sessao = await obter_sessao(session_id)
    if sessao is None:
        raise SessaoInexistente(session_id)
    return sessao


async def listar_eventos(session_id: str) -> list[dict]:
    sessao = await _sessao_existente(session_id)
    return [e.model_dump(mode="json", exclude_none=True) for e in sessao.events]


async def enviar_mensagem(session_id: str, texto: str) -> dict:
    sessao = await _sessao_existente(session_id)
    conteudo = types.Content(role="user", parts=[types.Part(text=texto)])
    return await _executar(sessao, conteudo)


async def responder_confirmacao(session_id: str, confirmacao_id: str, confirmado: bool) -> dict:
    sessao = await _sessao_existente(session_id)
    pendencia = next((p for p in confirmacoes.pendencias(sessao.events) if p.id == confirmacao_id), None)
    if pendencia is None:
        raise ConfirmacaoNaoPendente(confirmacao_id)
    return await _executar(sessao, confirmacoes.montar_resposta(pendencia, confirmado))


def _texto(evento: Event) -> str:
    if evento.partial or evento.author == "user" or not evento.content or not evento.content.parts:
        return ""
    return "".join(p.text for p in evento.content.parts if p.text and not p.thought).strip()


def _ultima_tool(eventos: list[Event]) -> types.FunctionResponse | None:
    respostas = [r for e in eventos for r in e.get_function_responses() if r.name in TOOLS_AURORA]
    return respostas[-1] if respostas else None


def _resposta_da_tool(saida: dict) -> str:
    status = saida.get("status")
    if status == "reservada":
        area = catalogo.encontrar_area(saida["area"])
        nome = area["nome"] if area else saida["area"]
        return f"Reserva confirmada: {nome} em {saida['data']}, código {saida['codigo']}."
    if status == "indisponivel":
        return "Essa data não está disponível."
    if status == "recusada":
        return "Tudo certo, nada foi reservado."
    if status == "autorizado":
        visitante = saida["visitante"]
        return f"Entrada de {visitante['nome']} liberada para {visitante['data']}."
    return ""


async def _recarregar(sessao: Session) -> Session:
    return await obter_session_service().get_session(
        app_name=config.APP_NAME, user_id=sessao.user_id, session_id=sessao.id
    )


async def _executar(sessao: Session, conteudo: types.Content) -> dict:
    inicio = len(sessao.events)
    resposta = ""
    try:
        async for evento in obter_runner().run_async(user_id=sessao.user_id, session_id=sessao.id, new_message=conteudo):
            texto = _texto(evento)
            if texto:
                resposta = texto
    except Exception:
        atual = await _recarregar(sessao)
        tool = _ultima_tool(atual.events[inicio:])
        if tool is None:
            raise
        _log.warning("falha depois da tool %s; resposta montada do status", tool.name, exc_info=True)
        resposta = _resposta_da_tool(tool.response or {})
    else:
        atual = await _recarregar(sessao)
    return {
        "resposta": resposta,
        "confirmacoes_pendentes": confirmacoes.para_api(confirmacoes.pendencias(atual.events)),
    }
