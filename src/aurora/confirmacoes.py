from dataclasses import dataclass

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
