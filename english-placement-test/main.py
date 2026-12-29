"""Servidor FastAPI, para colocar o site na internet.

Para usar só no seu computador, rodar.py é mais simples e não instala nada.
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import service
from engine import NotAllowed

app = FastAPI(title="Teste de nível de inglês", version="6.0.0",
              docs_url=None, redoc_url=None, openapi_url=None)  # não expõe a lista de rotas
app.mount("/static", StaticFiles(directory=service.STATIC_DIR), name="static")


MAX_BODY = 10_000  # bytes; nenhuma resposta do teste chega perto disso
LONG_CACHE = (".mp3", ".woff2")

SECURITY_HEADERS = {
    # A página só carrega o que é do próprio site. "blob:" é o áudio já baixado.
    "Content-Security-Policy": "default-src 'self'; media-src 'self' blob:; object-src 'none'; "
                               "base-uri 'none'; form-action 'self'; frame-ancestors 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
}


@app.middleware("http")
async def protect(request: Request, call_next):
    size = request.headers.get("content-length", "")
    if request.method == "POST" and not (size.isdigit() and int(size) <= MAX_BODY):
        return JSONResponse({"detail": "Pedido recusado."}, status_code=413)
    response = await call_next(request)
    response.headers.update(SECURITY_HEADERS)
    # O navegador confere se páginas e códigos mudaram; áudios e fontes ficam um dia.
    long = request.url.path.endswith(LONG_CACHE) and response.status_code == 200
    response.headers["Cache-Control"] = "public, max-age=86400" if long else "no-cache"
    return response


@app.exception_handler(NotAllowed)
async def not_allowed(request: Request, error: NotAllowed) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=409)


@app.exception_handler(service.SessionNotFound)
async def not_found(request: Request, error: service.SessionNotFound) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=404)


class FinishRequest(BaseModel):
    session_id: str


class OpenRequest(FinishRequest):
    go_to: int


class AnswerRequest(FinishRequest):
    question_id: str
    user_answer: str | None = Field(max_length=service.MAX_ANSWER_LENGTH)
    unsure: bool = False
    go_to: int | None = None


@app.get("/health")
async def health() -> dict:
    """A hospedagem consulta este endereço para saber se o site está no ar."""
    return {"status": "ok"}


@app.api_route("/", methods=["GET", "HEAD"])
async def index() -> FileResponse:
    return FileResponse(service.STATIC_DIR / "index.html")


@app.post("/api/start")
def start() -> dict:
    return service.start()


@app.get("/api/session/{session_id}")
def resume(session_id: str) -> dict:
    return service.resume(session_id)


@app.post("/api/answer")
def answer(body: AnswerRequest) -> dict:
    return service.answer(**body.model_dump())


@app.post("/api/open")
def open_question(body: OpenRequest) -> dict:
    return service.open_question(body.session_id, body.go_to)


@app.post("/api/finish")
def finish(body: FinishRequest) -> dict:
    return service.finish(body.session_id)
