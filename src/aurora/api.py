from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from aurora import catalogo, config, db, repositorio, runtime


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.inicializar()
    yield


app = FastAPI(title="Residencial Aurora", lifespan=lifespan)


class NovaSessao(BaseModel):
    apartamento: str


@app.exception_handler(runtime.SessaoInexistente)
async def sessao_inexistente(request: Request, exc: runtime.SessaoInexistente):
    return JSONResponse(status_code=404, content={"detail": "sessão não encontrada"})


@app.post("/sessoes", status_code=201)
async def criar_sessao(corpo: NovaSessao):
    if not catalogo.apartamento_existe(corpo.apartamento):
        raise HTTPException(status_code=422, detail="apartamento não encontrado")
    return {"session_id": await runtime.criar_sessao(corpo.apartamento)}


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
