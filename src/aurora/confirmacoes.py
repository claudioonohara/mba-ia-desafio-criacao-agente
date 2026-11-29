from dataclasses import dataclass

from google.genai import types

NOME = "adk_request_confirmation"


@dataclass(frozen=True)
class Pendencia:
    id: str
    acao: str
    detalhes: dict


def pendencias(eventos) -> list[Pendencia]:
    respondidas = {r.id for e in eventos for r in e.get_function_responses() if r.name == NOME}
    saida = []
    for evento in eventos:
        for call in evento.get_function_calls():
            if call.name != NOME or call.id in respondidas:
                continue
            args = call.args or {}
            original = args.get("originalFunctionCall") or {}
            confirmacao = args.get("toolConfirmation") or {}
            saida.append(Pendencia(
                id=call.id,
                acao=original.get("name", ""),
                detalhes={**(original.get("args") or {}), **(confirmacao.get("payload") or {})},
            ))
    return saida


def para_api(itens: list[Pendencia]) -> list[dict]:
    return [{"id": p.id, "acao": p.acao, "detalhes": p.detalhes} for p in itens]


def montar_resposta(pendencia: Pendencia, confirmado: bool) -> types.Content:
    return types.Content(role="user", parts=[types.Part(function_response=types.FunctionResponse(
        id=pendencia.id, name=NOME, response={"confirmed": confirmado}))])
