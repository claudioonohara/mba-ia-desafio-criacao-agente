import os
from pathlib import Path
from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[2]
load_dotenv(RAIZ / ".env")

DADOS = RAIZ / "dados"
VAR = RAIZ / "var"
CONDOMINIO_DB = VAR / "condominio.db"
SESSOES_DB = VAR / "sessoes.db"

APP_NAME = "aurora"
MODELO = os.getenv("AURORA_MODEL") or "gemini-3.5-flash"
HOST = "127.0.0.1"
PORTA = 8000
