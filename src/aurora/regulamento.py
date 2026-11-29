import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from aurora import config
from aurora.texto import slug

TITULO = re.compile(r"^## Capítulo ([IVXLC]+): (.+)$")


@dataclass(frozen=True)
class Capitulo:
    id: str
    romano: str
    titulo: str
    texto: str


@cache
def _carregar(caminho: Path) -> dict[str, Capitulo]:
    blocos: list[tuple[str, str, list[str]]] = []
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        m = TITULO.match(linha)
        if m:
            blocos.append((m.group(1), m.group(2), []))
        elif blocos:
            blocos[-1][2].append(linha)
    caps = {}
    for romano, titulo, linhas in blocos:
        cap = Capitulo(slug(titulo), romano, titulo, "\n".join(linhas).strip())
        caps[cap.id] = cap
    return caps


def capitulos() -> dict[str, Capitulo]:
    return _carregar(config.DADOS / "regulamento.md")


def indice() -> list[tuple[str, str]]:
    return [(c.id, f"Cap. {c.romano}: {c.titulo}") for c in capitulos().values()]


def obter(capitulo_id: str) -> Capitulo | None:
    return capitulos().get(capitulo_id)
