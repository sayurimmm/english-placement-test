"""Regras do site, sem depender de servidor: main.py e rodar.py usam este módulo."""

from __future__ import annotations

import mimetypes
import random
from pathlib import Path

from engine import TestSession, load_questions
from store import SessionNotFound, Store  # noqa: F401 (SessionNotFound é usado pelos servidores)

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
MAX_ANSWER_LENGTH = 300

# No Windows, outros programas podem trocar o tipo de .js no registro, e aí o
# navegador se recusa a abrir a página. Aqui os tipos ficam fixos.
for extension, kind in {
    ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml",
    ".mp3": "audio/mpeg", ".woff2": "font/woff2",
}.items():
    mimetypes.add_type(kind, extension)

QUESTIONS = load_questions(BASE_DIR / "questions.json")

store = Store(QUESTIONS)


def start() -> dict:
    session = store.create()
    return {"session_id": session.id, **state(session)}


def resume(session_id: str) -> dict:
    """Permite continuar de onde parou depois de recarregar a página."""
    with store.edit(session_id) as session:
        return state(session)


def answer(session_id: str, question_id: str, user_answer: str | None,
           unsure: bool = False, go_to: int | None = None) -> dict:
    """Salva (ou troca) uma resposta e abre a questão pedida; o padrão é a próxima.

    user_answer: None = em branco; "" = "não sei".
    """
    with store.edit(session_id) as session:
        session.save(question_id, user_answer, unsure)
        session.go_to(go_to or session.position + 1)
        return state(session)


def open_question(session_id: str, go_to: int) -> dict:
    """Abre uma questão a partir da conferência, sem mexer nas respostas."""
    with store.edit(session_id) as session:
        session.go_to(go_to)
        return state(session)


def finish(session_id: str) -> dict:
    """Encerra o teste. Exige todas as respostas e não pode ser desfeito."""
    with store.edit(session_id) as session:
        session.finish()
        return state(session)


def state(session: TestSession) -> dict:
    """Questão aberta (ou a conferência, sem questão) ou o resultado final."""
    if session.finished:
        return {"finished": True, **session.result()}
    return {
        "finished": False,
        "question": public_question(session),
        "user_answer": session.current.user_answer if session.current else None,
        "unsure": session.current.unsure if session.current else False,
        "current_index": session.position,
        "total": session.total,
        "answered": [item.answered for item in session.items],
    }


def public_question(session: TestSession) -> dict | None:
    """Só o que o navegador precisa: sem resposta, porcentagens, explicação nem nível."""
    if session.current is None:
        return None
    q = session.current.question
    options = None
    if q.options:
        # Embaralha sempre igual para a mesma sessão e questão (ex.: ao voltar).
        texts = [o.text for o in q.options]
        options = random.Random(session.id + q.id).sample(texts, len(texts))
    # Com gravação, a transcrição não sai do servidor. Sem gravação, ela é
    # enviada para o navegador ler em voz alta.
    recorded = q.skill == "audio" and (STATIC_DIR / "audio" / f"{q.id}.mp3").exists()
    return {
        "id": q.id,
        "skill": q.skill,
        "type": q.type,
        "prompt": q.prompt,
        "hint": q.hint,
        "passage": None if recorded else q.passage,
        "audio_url": f"/static/audio/{q.id}.mp3" if recorded else None,
        "options": options,
    }
