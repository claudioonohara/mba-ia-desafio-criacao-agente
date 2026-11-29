from google.adk.tools import ToolContext

from aurora import catalogo, repositorio
from aurora.tools.contexto import apartamento, validar_data


def _entrada(area: str, data: str) -> tuple[dict | None, str | None, dict | None]:
    encontrada = catalogo.encontrar_area(area) if isinstance(area, str) else None
    if encontrada is None:
        nomes = ", ".join(a["nome"] for a in catalogo.areas())
        return None, None, {"status": "erro", "mensagem": f"Área desconhecida. Áreas disponíveis: {nomes}."}
    valida = validar_data(data)
    if valida is None:
        return None, None, {"status": "erro", "mensagem": "Data inválida. Use o formato AAAA-MM-DD, por exemplo 2030-04-20."}
    return encontrada, valida, None


def _reais(valor: float) -> str:
    return f"{valor:.2f}".replace(".", ",")


def listar_areas() -> dict:
    """Lista as áreas comuns que podem ser reservadas, com id, nome e taxa em reais. `gera_cobranca` é verdadeiro quando a taxa é maior que zero."""
    return {
        "areas": [
            {"id": a["id"], "nome": a["nome"], "taxa": a["taxa"], "gera_cobranca": a["taxa"] > 0}
            for a in catalogo.areas()
        ]
    }


def verificar_disponibilidade(area: str, data: str, tool_context: ToolContext) -> dict:
    """Diz se uma área está livre numa data. `area` é o id ou o nome da área e `data` vem no formato AAAA-MM-DD (ex.: 2030-04-20). Devolve `livre` verdadeiro ou falso, ou `status` "erro" com uma mensagem quando a área ou a data são inválidas."""
    apartamento(tool_context)
    encontrada, data, erro = _entrada(area, data)
    if erro:
        return erro
    return {"area": encontrada["id"], "data": data, "livre": repositorio.data_livre(encontrada["id"], data)}


def listar_minhas_reservas(tool_context: ToolContext) -> dict:
    """Lista as reservas ativas do apartamento do morador, com código, área e data."""
    return {"reservas": repositorio.listar_reservas(apartamento(tool_context))}


def cancelar_reserva(area: str, data: str, tool_context: ToolContext) -> dict:
    """Cancela a reserva ativa do morador de uma área numa data. Não pede confirmação. `area` é o id ou o nome da área e `data` vem no formato AAAA-MM-DD (ex.: 2030-03-09). Status: "cancelada" (reserva cancelada), "nao_encontrada" (o morador não tem reserva ativa dessa área nessa data) ou "erro" (área ou data inválida)."""
    apto = apartamento(tool_context)
    encontrada, data, erro = _entrada(area, data)
    if erro:
        return erro
    reserva = repositorio.cancelar_reserva(apto, encontrada["id"], data)
    if reserva is None:
        return {"status": "nao_encontrada", "mensagem": "Você não tem reserva ativa dessa área nessa data."}
    return {"status": "cancelada", "reserva": reserva}


def reservar_area(area: str, data: str, tool_context: ToolContext) -> dict:
    """Reserva uma área comum para o apartamento do morador. `area` é o id ou o nome da área e `data` vem no formato AAAA-MM-DD (ex.: 2030-04-20). Chame direto, sem pedir confirmação no chat: se a área tem taxa, o sistema pede ao morador, pelo aplicativo, a aprovação da cobrança. Status: "reservada" (reserva feita, com o código), "aguardando_confirmacao" (a cobrança espera a aprovação do morador e nada foi reservado ainda), "recusada" (o morador recusou a cobrança e nada foi reservado; não chame de novo), "indisponivel" (a data já está ocupada) ou "erro" (área ou data inválida)."""
    apto = apartamento(tool_context)
    encontrada, data, erro = _entrada(area, data)
    if erro:
        return erro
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
            tool_context.actions.skip_summarization = True
            return {
                "status": "aguardando_confirmacao",
                **alvo,
                "taxa": taxa,
                "mensagem": "Aguardando o morador aprovar a cobrança pelo aplicativo.",
            }
        if not conf.confirmed:
            return {"status": "recusada", **alvo, "mensagem": "O morador recusou a cobrança. Nada foi reservado."}
    codigo = repositorio.criar_reserva(apto, encontrada["id"], data)
    if codigo is None:
        return {"status": "indisponivel", **alvo}
    return {"status": "reservada", "codigo": codigo, **alvo, "taxa": taxa}


TOOLS_RESERVAS = [listar_areas, verificar_disponibilidade, listar_minhas_reservas, cancelar_reserva, reservar_area]
