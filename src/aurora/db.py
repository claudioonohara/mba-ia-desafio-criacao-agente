import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

from aurora import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS reservas (
  codigo       TEXT PRIMARY KEY,
  apartamento  TEXT NOT NULL,
  area         TEXT NOT NULL,
  data         TEXT NOT NULL,
  status       TEXT NOT NULL DEFAULT 'ativa' CHECK (status IN ('ativa', 'cancelada')),
  criada_em    TEXT NOT NULL,
  cancelada_em TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_reserva_ativa ON reservas(area, data) WHERE status = 'ativa';
CREATE TABLE IF NOT EXISTS visitantes (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  apartamento TEXT NOT NULL,
  nome        TEXT NOT NULL,
  data        TEXT NOT NULL,
  criado_em   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessoes (
  session_id  TEXT PRIMARY KEY,
  apartamento TEXT NOT NULL,
  criada_em   TEXT NOT NULL
);
"""


def agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def conectar() -> sqlite3.Connection:
    config.CONDOMINIO_DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.CONDOMINIO_DB, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


@contextmanager
def transacao(conn: sqlite3.Connection):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def criar_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)


def apagar(caminho: Path) -> None:
    for sufixo in ("", "-wal", "-shm"):
        Path(f"{caminho}{sufixo}").unlink(missing_ok=True)


def _ler_dados(nome: str) -> list[dict]:
    return json.loads((config.DADOS / nome).read_text(encoding="utf-8"))


def recriar() -> None:
    apagar(config.CONDOMINIO_DB)
    momento = agora()
    reservas = _ler_dados("reservas.json")
    visitantes = _ler_dados("visitantes.json")
    with closing(conectar()) as conn:
        criar_schema(conn)
        with transacao(conn):
            conn.executemany(
                "INSERT INTO reservas (codigo, apartamento, area, data, status, criada_em) "
                "VALUES (?, ?, ?, ?, 'ativa', ?)",
                [(r["codigo"], r["apartamento"], r["area"], r["data"], momento) for r in reservas],
            )
            conn.executemany(
                "INSERT INTO visitantes (apartamento, nome, data, criado_em) VALUES (?, ?, ?, ?)",
                [(v["apartamento"], v["nome"], v["data"], momento) for v in visitantes],
            )


def inicializar() -> None:
    if not config.CONDOMINIO_DB.exists():
        recriar()
        return
    with closing(conectar()) as conn:
        criar_schema(conn)
