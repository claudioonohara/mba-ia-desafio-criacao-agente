import re
from datetime import date

from google.adk.tools import ToolContext

from aurora import catalogo

_FORMATO_DATA = re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)


def apartamento(tool_context: ToolContext) -> str:
    numero = tool_context.user_id
    espelho = tool_context.state.get("apartamento")
    if not numero or (espelho is not None and espelho != numero) or not catalogo.apartamento_existe(numero):
        raise PermissionError("sessão sem apartamento válido")
    return numero


def validar_data(texto: str) -> str | None:
    if not isinstance(texto, str) or not _FORMATO_DATA.fullmatch(texto):
        return None
    try:
        date.fromisoformat(texto)
    except ValueError:
        return None
    return texto
