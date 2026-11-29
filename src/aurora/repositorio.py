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


def listar_visitantes(apartamento: str) -> list[dict]:
    with closing(db.conectar()) as conn:
        linhas = conn.execute(
            "SELECT nome, data FROM visitantes WHERE apartamento = ? ORDER BY data, nome",
            (apartamento,),
        ).fetchall()
    return [dict(linha) for linha in linhas]


def criar_visitante(apartamento: str, nome: str, data: str) -> dict:
    with closing(db.conectar()) as conn:
        with db.transacao(conn):
            conn.execute(
                "INSERT INTO visitantes (apartamento, nome, data, criado_em) VALUES (?, ?, ?, ?)",
                (apartamento, nome, data, db.agora()),
            )
    return {"nome": nome, "data": data}


def registrar_sessao(session_id: str, apartamento: str) -> None:
    with closing(db.conectar()) as conn:
        with db.transacao(conn):
            conn.execute(
                "INSERT INTO sessoes (session_id, apartamento, criada_em) VALUES (?, ?, ?)",
                (session_id, apartamento, db.agora()),
            )


def apartamento_da_sessao(session_id: str) -> str | None:
    with closing(db.conectar()) as conn:
        linha = conn.execute(
            "SELECT apartamento FROM sessoes WHERE session_id = ?",
            (session_id,),
        ).fetchone()
    return linha["apartamento"] if linha else None
