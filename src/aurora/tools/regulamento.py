from aurora import regulamento


def consultar_regulamento(capitulo: str) -> dict:
    """Devolve o texto de um capítulo do regulamento interno. `capitulo` é o id do capítulo (veja a lista na sua instrução)."""
    cap = regulamento.obter(capitulo)
    if cap is None:
        return {"erro": "Capítulo desconhecido.", "capitulos_validos": list(regulamento.capitulos())}
    return {"capitulo": cap.romano, "titulo": cap.titulo, "texto": cap.texto}
