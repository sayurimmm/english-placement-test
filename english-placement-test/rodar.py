"""Liga o site neste computador, só com o Python. Não precisa instalar mais nada.

    py rodar.py          (Windows)
    python3 rodar.py     (Mac e Linux)

Atende só este computador. Para colocar na internet, use main.py.
"""

from __future__ import annotations

import json
import mimetypes
import os
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

if sys.version_info < (3, 10):
    sys.exit("Este site precisa do Python 3.10 ou mais novo.")

import service  # noqa: E402
from engine import NotAllowed  # noqa: E402

PORTS = range(8000, 8011)  # se a primeira estiver ocupada, tenta as seguintes
MAX_BODY = 10_000


def read_fields(data: object, **types) -> dict:
    """Confere os campos recebidos. Um tipo com None marca campo opcional."""
    if not isinstance(data, dict):
        raise ValueError("Envie um objeto JSON.")
    fields = {name: data.get(name) for name in types}
    for name, allowed in types.items():
        if type(fields[name]) not in allowed:
            raise ValueError(f"Campo inválido: {name}")
    return fields


def api_answer(data: object) -> dict:
    none = type(None)
    fields = read_fields(data, session_id=(str,), question_id=(str,), user_answer=(str, none),
                         unsure=(bool, none), go_to=(int, none))
    if len(fields["user_answer"] or "") > service.MAX_ANSWER_LENGTH:
        raise ValueError("Resposta longa demais.")
    return service.answer(**{**fields, "unsure": bool(fields["unsure"])})


ROUTES = {
    "/api/start": lambda data: service.start(),
    "/api/answer": api_answer,
    "/api/open": lambda data: service.open_question(**read_fields(data, session_id=(str,), go_to=(int,))),
    "/api/finish": lambda data: service.finish(**read_fields(data, session_id=(str,))),
}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        path = unquote(urlsplit(self.path).path)
        if path == "/":
            self.send_page(service.STATIC_DIR / "index.html")
        elif path.startswith("/static/"):
            self.send_page(service.STATIC_DIR / path.removeprefix("/static/"))
        elif path.startswith("/api/session/"):
            self.run(lambda: service.resume(path.removeprefix("/api/session/")))
        else:
            self.send_json({"detail": "Página não encontrada."}, 404)

    def do_POST(self) -> None:
        length = self.headers.get("Content-Length", "0")
        if not length.isdigit() or int(length) > MAX_BODY:
            self.close_connection = True
            return self.send_json({"detail": "Pedido grande demais."}, 413)
        body = self.rfile.read(int(length))
        action = ROUTES.get(urlsplit(self.path).path)
        if action is None:
            return self.send_json({"detail": "Página não encontrada."}, 404)
        self.run(lambda: action(json.loads(body or b"{}")))

    def run(self, action) -> None:
        try:
            result, status = action(), 200
        except service.SessionNotFound as error:
            result, status = {"detail": str(error)}, 404
        except NotAllowed as error:
            result, status = {"detail": str(error)}, 409
        except ValueError as error:  # inclui JSON malformado
            result, status = {"detail": str(error)}, 422
        self.send_json(result, status)

    def send_page(self, file: Path) -> None:
        file = file.resolve()
        # Só entrega arquivos da pasta static: as respostas ficam fora dela.
        if not file.is_relative_to(service.STATIC_DIR) or not file.is_file():
            return self.send_json({"detail": "Página não encontrada."}, 404)
        kind = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        if kind.startswith("text/"):
            kind += "; charset=utf-8"
        self.send_bytes(file.read_bytes(), kind)

    def send_json(self, data: dict, status: int = 200) -> None:
        self.send_bytes(json.dumps(data, ensure_ascii=False).encode(), "application/json", status)

    def send_bytes(self, content: bytes, kind: str, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, *args) -> None:
        """Não enche a janela com uma linha por pedido."""


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # No Windows, reutilizar o endereço deixaria dois servidores na mesma porta.
    allow_reuse_address = os.name != "nt"


def create_server() -> Server:
    for port in PORTS:
        try:
            return Server(("127.0.0.1", port), Handler)
        except OSError:
            continue
    sys.exit(f"As portas {PORTS[0]} a {PORTS[-1]} estão ocupadas. Feche outras janelas do site e tente de novo.")


def main() -> None:
    server = create_server()
    url = f"http://127.0.0.1:{server.server_port}"
    print("\nO site está ligado:", url)
    print("Deixe esta janela aberta. Para desligar, feche a janela ou aperte Ctrl + C.\n", flush=True)
    webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Site desligado.")


if __name__ == "__main__":
    main()
