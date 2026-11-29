import logging
from contextlib import asynccontextmanager, contextmanager

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from aurora import catalogo, config, db, repositorio, runtime

_log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.inicializar()
    yield


app = FastAPI(title="Residencial Aurora", lifespan=lifespan)


class NovaSessao(BaseModel):
    apartamento: str


class Mensagem(BaseModel):
    texto: str


class RespostaConfirmacao(BaseModel):
    id: str
    confirmado: bool


@app.exception_handler(runtime.SessaoInexistente)
async def sessao_inexistente(request: Request, exc: runtime.SessaoInexistente):
    return JSONResponse(status_code=404, content={"detail": "sessão não encontrada"})


@app.exception_handler(runtime.ConfirmacaoNaoPendente)
async def confirmacao_nao_pendente(request: Request, exc: runtime.ConfirmacaoNaoPendente):
    return JSONResponse(
        status_code=409, content={"detail": "não existe confirmação pendente com esse id nesta sessão"}
    )


@contextmanager
def _assistente():
    try:
        yield
    except (runtime.SessaoInexistente, runtime.ConfirmacaoNaoPendente):
        raise
    except Exception:
        _log.exception("falha do assistente")
        raise HTTPException(status_code=503, detail="assistente indisponível, tente de novo") from None


@app.post("/sessoes", status_code=201)
async def criar_sessao(corpo: NovaSessao):
    if not catalogo.apartamento_existe(corpo.apartamento):
        raise HTTPException(status_code=422, detail="apartamento não encontrado")
    return {"session_id": await runtime.criar_sessao(corpo.apartamento)}


@app.post("/sessoes/{session_id}/mensagens")
async def enviar_mensagem(session_id: str, corpo: Mensagem):
    with _assistente():
        return await runtime.enviar_mensagem(session_id, corpo.texto)


@app.post("/sessoes/{session_id}/confirmacoes")
async def responder_confirmacao(session_id: str, corpo: RespostaConfirmacao):
    with _assistente():
        return await runtime.responder_confirmacao(session_id, corpo.id, corpo.confirmado)


@app.get("/sessoes/{session_id}/eventos")
async def listar_eventos(session_id: str):
    return await runtime.listar_eventos(session_id)


@app.get("/apartamentos/{numero}/reservas")
def listar_reservas(numero: str):
    return repositorio.listar_reservas(numero)


@app.get("/apartamentos/{numero}/visitantes")
def listar_visitantes(numero: str):
    return repositorio.listar_visitantes(numero)


def main() -> None:
    uvicorn.run("aurora.api:app", host=config.HOST, port=config.PORTA)
