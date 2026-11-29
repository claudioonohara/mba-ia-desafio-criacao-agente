import secrets
import sqlite3
from contextlib import closing

from aurora import db


def _novo_codigo() -> str:
    return "RSV-" + secrets.token_hex(4).upper()


def listar_reservas(apartamento: str) -> list[dict]:
    with closing(db.conectar()) as conn:
        linhas = conn.execute(
            "SELECT codigo, area, data FROM reservas "
            "WHERE apartamento = ? AND status = 'ativa' ORDER BY data, codigo",
            (apartamento,),
        ).fetchall()
    return [dict(linha) for linha in linhas]


def data_livre(area: str, data: str) -> bool:
    with closing(db.conectar()) as conn:
        linha = conn.execute(
            "SELECT 1 FROM reservas WHERE area = ? AND data = ? AND status = 'ativa'",
            (area, data),
        ).fetchone()
    return linha is None


def criar_reserva(apartamento: str, area: str, data: str) -> str | None:
    with closing(db.conectar()) as conn:
        for _ in range(5):
            codigo = _novo_codigo()
            try:
                with db.transacao(conn):
                    conn.execute(
                        "INSERT INTO reservas (codigo, apartamento, area, data, status, criada_em) "
                        "VALUES (?, ?, ?, ?, 'ativa', ?)",
                        (codigo, apartamento, area, data, db.agora()),
                    )
            except sqlite3.IntegrityError as erro:
                if "reservas.codigo" in str(erro):
                    continue
                return None
            return codigo
    raise RuntimeError("não foi possível gerar um código de reserva único")


def cancelar_reserva(apartamento: str, area: str, data: str) -> dict | None:
    with closing(db.conectar()) as conn:
        with db.transacao(conn):
            linhas = conn.execute(
                "UPDATE reservas SET status = 'cancelada', cancelada_em = ? "
                "WHERE apartamento = ? AND area = ? AND data = ? AND status = 'ativa' "
                "RETURNING codigo, area, data",
                (db.agora(), apartamento, area, data),
            ).fetchall()
    return dict(linhas[0]) if linhas else None
