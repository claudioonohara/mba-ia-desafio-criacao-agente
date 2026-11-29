import socket
import sys
from contextlib import closing

from aurora import config, db


def _api_rodando() -> bool:
    try:
        with socket.create_connection((config.HOST, config.PORTA), timeout=0.5):
            return True
    except OSError:
        return False


def main() -> None:
    if _api_rodando():
        sys.exit(f"a API está rodando em {config.HOST}:{config.PORTA}; pare a API antes de restaurar")
    db.recriar()
    db.apagar(config.SESSOES_DB)
    with closing(db.conectar()) as conn:
        reservas = conn.execute("SELECT count(*) FROM reservas").fetchone()[0]
        visitantes = conn.execute("SELECT count(*) FROM visitantes").fetchone()[0]
    print(f"restaurado: {reservas} reservas, {visitantes} visitantes; sessões apagadas")
