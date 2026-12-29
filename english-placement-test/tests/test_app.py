"""Rode com:  python -m pytest"""

import json
import os
import random
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["DATA_DIR"] = tempfile.mkdtemp()  # não mexe nos dados de verdade

import engine  # noqa: E402
import main  # noqa: E402
import rodar  # noqa: E402
import service  # noqa: E402
import store  # noqa: E402

client = TestClient(main.app)
BY_ID = {q.id: q for q in service.QUESTIONS}


def theta_of(session_id):
    with service.store.edit(session_id) as session:
        return session.theta


def send(session_id, question, answer, **extra):
    body = {"session_id": session_id, "question_id": question["id"], "user_answer": answer, **extra}
    return client.post("/api/answer", json=body)


def finish(session_id):
    return client.post("/api/finish", json={"session_id": session_id})


def answer_all(choose):
    """Responde tudo e para na conferência. Devolve (sessão, questões, thetas)."""
    data = client.post("/api/start").json()
    session_id, questions, thetas = data["session_id"], [], [engine.START_THETA]
    while data["question"]:
        question = data["question"]
        assert not {"answer", "accepted_answers", "partial_answers", "explanation", "cefr_level"} & set(question)
        assert all(isinstance(o, str) for o in question["options"] or [])  # sem as porcentagens
        questions.append(question)
        data = send(session_id, question, choose(BY_ID[question["id"]])).json()
        thetas.append(theta_of(session_id))
    return session_id, questions, thetas


def take_test(choose):
    session_id, questions, thetas = answer_all(choose)
    return [q["id"] for q in questions], thetas, finish(session_id).json()


def test_all_right_reaches_c2():
    ids, thetas, result = take_test(lambda q: f"  {q.answer.upper()} ")
    assert BY_ID[ids[0]].cefr_level == "B1"
    assert len(set(ids)) == engine.TOTAL_QUESTIONS
    assert thetas == sorted(thetas)
    assert result["cefr_level"] == "C2"


def test_all_wrong_reaches_a1():
    _, thetas, result = take_test(lambda q: "")
    assert thetas == sorted(thetas, reverse=True)
    assert result["cefr_level"] == "A1"


def test_bank_has_100_questions():
    assert len(service.QUESTIONS) == 100


def test_every_draw_has_at_least_five_of_each_skill():
    for chance in (0, 0.5, 1):
        for _ in range(40):
            session = engine.TestSession(service.QUESTIONS)
            while session.current:
                q = session.current.question
                session.save(q.id, q.answer if random.random() < chance else "")
                session.go_to(session.position + 1)
            drawn = [i.question for i in session.items]
            assert len({q.id for q in drawn}) == len(drawn) == 25
            for skill in engine.SKILLS:
                assert sum(q.skill == skill for q in drawn) >= 5


def test_go_back_and_change_answer():
    data = client.post("/api/start").json()
    session_id, first = data["session_id"], data["question"]
    second = send(session_id, first, "").json()["question"]
    back = send(session_id, second, None, go_to=1).json()
    assert back["question"] == first and back["user_answer"] == ""
    before = theta_of(session_id)
    again = send(session_id, first, BY_ID[first["id"]].answer).json()
    assert again["question"] == second and again["answered"] == [True, False]
    assert theta_of(session_id) > before


def test_cannot_finish_with_blank_answers():
    session_id, questions, _ = answer_all(lambda q: q.answer)
    send(session_id, questions[3], None, go_to=5)
    assert finish(session_id).status_code == 409
    assert client.get(f"/api/session/{session_id}").json()["answered"][3] is False
    send(session_id, questions[3], "", go_to=5)
    assert finish(session_id).json()["finished"]


def test_finished_test_is_locked():
    session_id, questions, _ = answer_all(lambda q: "")
    result = finish(session_id).json()
    assert send(session_id, questions[0], "x").status_code == 409
    assert client.post("/api/open", json={"session_id": session_id, "go_to": 1}).status_code == 409
    assert finish(session_id).json() == result
    assert client.get(f"/api/session/{session_id}").json() == result


def test_cannot_skip_ahead():
    data = client.post("/api/start").json()
    assert send(data["session_id"], data["question"], "", go_to=5).status_code == 409
    assert send("x", data["question"], "").status_code == 404


def test_every_audio_question_has_a_recording():
    for q in service.QUESTIONS:
        if q.skill == "audio":
            assert client.get(f"/static/audio/{q.id}.mp3").headers["content-type"] == "audio/mpeg"


def test_audio_transcript_stays_on_the_server():
    _, questions, _ = answer_all(lambda q: q.answer)
    for q in questions:
        if q["skill"] == "audio":
            assert q["passage"] is None and q["audio_url"]


@pytest.mark.parametrize("text", ["am", " AM. ", "’m", "'m"])
def test_answer_variations(text):
    assert BY_ID["a1-gra-2"].grade(text) == (100, None)


def test_page_mentions_the_right_number_of_questions():
    assert f"São {engine.TOTAL_QUESTIONS} questões" in client.get("/").text


def test_partial_scores_and_typos():
    assert BY_ID["b2-gra-1"].grade("began") == (70, "verb_form")
    assert BY_ID["a2-voc-2"].grade("chaep") == (80, "spelling")
    assert BY_ID["a2-voc-2"].grade("banana") == (0, "context")


def test_better_answers_never_lower_the_level():
    """Na mesma questão, quanto maior a %, maior o nível estimado."""
    for q in service.QUESTIONS:
        for start in (-1, 0, 1):  # aluno abaixo, no nível e acima da questão
            thetas = []
            for choice in sorted(q.options or q.partial_answers, key=lambda c: c.score):
                item = engine.Item(q, choice.text)
                thetas.append((choice.score, engine.estimate_theta([item], q.difficulty + start, 0.6)[0]))
            for (s1, t1), (s2, t2) in zip(thetas, thetas[1:]):
                assert t2 > t1 if s2 > s1 else abs(t2 - t1) < 1e-9, q.id


def test_diagnosis():
    def nearest_mistake(q):
        return max((c for c in q.options or q.partial_answers if c.score < 100), key=lambda c: c.score).text

    session_id, questions, _ = answer_all(nearest_mistake)
    right = BY_ID[questions[0]["id"]].answer
    send(session_id, questions[0], right, unsure=True, go_to=2)
    send(session_id, questions[1], "", unsure=True, go_to=3)
    result = finish(session_id).json()
    diagnosis = result["diagnosis"]
    assert diagnosis["unsure_right"] == [1]
    assert diagnosis["dont_know"] == [2]
    assert diagnosis["sure_wrong"] == list(range(3, 26))
    assert sorted(n for p in diagnosis["patterns"] for n in p["questions"]) == list(range(3, 26))
    counts = [len(p["questions"]) for p in diagnosis["patterns"]]
    assert counts == sorted(counts, reverse=True)
    assert 4 < result["score_summary"]["score"] < 100


@pytest.fixture(scope="module")
def simple_server():
    server = rodar.Server(("127.0.0.1", 0), rodar.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def call(url, body=None):
    """Devolve (status, tipo, conteúdo) de um pedido ao servidor simples."""
    data = None if body is None else body if isinstance(body, bytes) else json.dumps(body).encode()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(urllib.request.Request(url, data)) as response:
            return response.status, response.headers["Content-Type"], response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.headers["Content-Type"], error.read()


def test_simple_server_runs_a_whole_test(simple_server):
    def post(path, body):
        status, _, content = call(simple_server + path, body)
        return status, json.loads(content)

    _, data = post("/api/start", {})
    session_id = data["session_id"]
    assert post("/api/finish", {"session_id": session_id})[0] == 409
    while data["question"]:
        q = data["question"]
        _, data = post("/api/answer", {"session_id": session_id, "question_id": q["id"],
                                       "user_answer": BY_ID[q["id"]].answer, "unsure": False,
                                       "go_to": data["current_index"] + 1})
    assert post("/api/open", {"session_id": session_id, "go_to": 3})[1]["current_index"] == 3
    _, result = post("/api/finish", {"session_id": session_id})
    assert result["cefr_level"] == "C2"
    assert json.loads(call(f"{simple_server}/api/session/{session_id}")[2]) == result


def test_simple_server_files_and_bad_requests(simple_server):
    assert call(simple_server + "/")[0] == 200
    assert call(simple_server + "/static/app.js")[1].startswith("text/javascript")
    assert call(simple_server + "/static/audio/sound-check.mp3")[1] == "audio/mpeg"
    for path in ("/questions.json", "/static/../questions.json", "/static/%2e%2e/questions.json",
                 "/static/..%5cquestions.json", "/static/", "/nada"):
        assert call(simple_server + path)[0] == 404, path
    assert call(simple_server + "/api/answer", b"{quebrado")[0] == 422
    assert call(simple_server + "/api/answer", {"session_id": 1})[0] == 422
    assert call(simple_server + "/api/finish", {"session_id": "x"})[0] == 404
    assert call(simple_server + "/api/start", b"x" * 20_000)[0] == 413


def test_test_survives_a_restart():
    session_id, questions, _ = answer_all(lambda q: q.answer)
    before = client.get(f"/api/session/{session_id}").json()
    reopened = store.Store(service.QUESTIONS)  # como um servidor recém-ligado
    with reopened.edit(session_id) as session:
        assert service.state(session) == before
        assert len(session.items) == 25


def test_failed_request_saves_nothing():
    data = client.post("/api/start").json()
    assert send(data["session_id"], data["question"], "x", go_to=9).status_code == 409
    assert client.get(f"/api/session/{data['session_id']}").json()["user_answer"] is None


def test_old_sessions_are_deleted(monkeypatch):
    session_id = client.post("/api/start").json()["session_id"]
    monkeypatch.setattr(store, "KEEP_FOR", -1)
    assert client.get(f"/api/session/{session_id}").status_code == 404
    monkeypatch.setattr(store, "MAX_SESSIONS", 3)
    monkeypatch.setattr(store, "KEEP_FOR", 60)
    ids = [client.post("/api/start").json()["session_id"] for _ in range(5)]
    alive = [client.get(f"/api/session/{i}").status_code == 200 for i in ids]
    assert alive == [False, False, True, True, True]


def test_public_server_is_protected():
    page = client.get("/")
    assert "default-src 'self'" in page.headers["content-security-policy"]
    assert client.get("/health").json() == {"status": "ok"}
    for path in ("/docs", "/openapi.json", "/questions.json", "/static/../questions.json", "/data/testes.db"):
        assert client.get(path).status_code == 404, path
    assert client.post("/api/answer", content=b"x" * 20_000).status_code == 413
