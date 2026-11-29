import json
from functools import cache
from pathlib import Path

from aurora import config
from aurora.texto import slug


@cache
def _carregar(caminho: Path) -> list[dict]:
    return json.loads(caminho.read_text(encoding="utf-8"))


def areas() -> list[dict]:
    return _carregar(config.DADOS / "areas.json")


def encontrar_area(texto: str) -> dict | None:
    s = slug(texto)
    for area in areas():
        if s in (area["id"], slug(area["nome"])):
            return area
    if len(s) < 3:
        return None
    candidatas = [a for a in areas() if s in a["id"] or s in slug(a["nome"])]
    return candidatas[0] if len(candidatas) == 1 else None


def apartamentos() -> list[dict]:
    return _carregar(config.DADOS / "apartamentos.json")


def apartamento_existe(numero: str) -> bool:
    return any(a["numero"] == numero for a in apartamentos())
