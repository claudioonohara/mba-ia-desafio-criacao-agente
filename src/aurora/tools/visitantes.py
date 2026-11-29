from google.adk.tools import FunctionTool, ToolContext

from aurora import repositorio
from aurora.tools.contexto import apartamento, validar_data

_MAX_NOME = 100


def _validar(nome: str, data: str) -> tuple[str, str] | str:
    normalizado = " ".join(nome.split()) if isinstance(nome, str) else ""
    if not normalizado or len(normalizado) > _MAX_NOME:
        return f"Nome inválido. Informe o nome do visitante, com até {_MAX_NOME} caracteres."
    valida = validar_data(data)
    if valida is None:
        return "Data inválida. Use o formato AAAA-MM-DD, por exemplo 2030-04-21."
    return normalizado, valida


def dados_validos(nome: str, data: str, **kwargs) -> bool:
    return not isinstance(_validar(nome, data), str)


def listar_meus_visitantes(tool_context: ToolContext) -> dict:
    """Lista os visitantes autorizados do apartamento do morador, com nome e data."""
    return {"visitantes": repositorio.listar_visitantes(apartamento(tool_context))}


def autorizar_visitante(nome: str, data: str, tool_context: ToolContext) -> dict:
    """Autoriza a entrada de um visitante no apartamento do morador numa data. `nome` é o nome do visitante e `data` vem no formato AAAA-MM-DD (ex.: 2030-04-21). Chame direto, sem pedir confirmação no chat: o sistema pede ao morador, pelo aplicativo, a aprovação da liberação, e o visitante só é autorizado depois dela. Status: "autorizado" (visitante liberado), "nao_confirmado" (o morador não aprovou e nada foi gravado; não chame de novo) ou "erro" (nome ou data inválidos; corrija e chame de novo)."""
    apto = apartamento(tool_context)
    entrada = _validar(nome, data)
    if isinstance(entrada, str):
        return {"status": "erro", "mensagem": entrada}
    conf = tool_context.tool_confirmation
    if conf is None or not conf.confirmed:
        return {"status": "nao_confirmado", "mensagem": "A liberação não foi aprovada pelo morador. Nada foi gravado."}
    nome, data = entrada
    return {"status": "autorizado", "visitante": repositorio.criar_visitante(apto, nome, data)}


autorizar_visitante_tool = FunctionTool(autorizar_visitante, require_confirmation=dados_validos)

TOOLS_VISITANTES = [listar_meus_visitantes, autorizar_visitante_tool]
