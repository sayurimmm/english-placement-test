"""Motor adaptativo do teste (CAT simplificado).

A habilidade do aluno (theta) usa a mesma escala da dificuldade das questões:
1 = A1, 2 = A2, 3 = B1, 4 = B2, 5 = C1, 6 = C2.

Depois de cada resposta, theta é reestimado com TODAS as respostas dadas até ali
(média a posteriori em um modelo IRT de 3 parâmetros). Na prática:
  - acertar sempre aumenta theta e errar sempre diminui;
  - acertar uma questão difícil vale mais do que acertar uma fácil;
  - em múltipla escolha, o modelo desconta a chance de acerto no chute;
  - entre duas respostas erradas, a que está mais perto da certa derruba menos theta.

O último ponto segue a ideia dos modelos "nested logit" (Suh e Bolt, 2010): primeiro
conta se a resposta está certa; se não está, conta qual alternativa foi escolhida.

Este módulo não conhece HTTP e só usa a biblioteca padrão do Python.
"""

from __future__ import annotations

import json
import math
import random
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path

LEVELS = ["A1", "A2", "B1", "B2", "C1", "C2"]
SKILLS = ["grammar", "vocabulary", "reading", "audio"]
TYPES = ["multiple_choice", "fill_blank"]

TOTAL_QUESTIONS = 25
START_THETA = 3.0          # B1
PRIOR_SD = 1.6             # incerteza inicial, em níveis CEFR
SKILL_PRIOR_SD = 0.8       # quanto uma habilidade pode se afastar do nível geral
DISCRIMINATION = 1.7       # quão bem uma questão separa quem sabe de quem não sabe
MIN_PER_SKILL = 5          # mínimo de questões de cada habilidade em todo teste
DRAW_RANGE = 1.0           # o sorteio inclui questões até esta distância do nível atual

DISTRACTOR_WEIGHT = 1.0    # quanto a alternativa errada escolhida pesa em theta
NEAR_MISS = 60             # a partir desta %, um erro conta como "quase acertou"
TYPO_SCORE = 80            # % para a palavra certa com um erro de digitação

ERRORS = json.loads((Path(__file__).resolve().parent / "errors.json").read_text(encoding="utf-8"))

GRID = [i / 20 for i in range(0, 141)]  # valores possíveis de theta: 0.0 a 7.0


# --------------------------------------------------------------------------- #
# Banco de questões
# --------------------------------------------------------------------------- #
@dataclass
class Choice:
    """Uma resposta possível: quanto está certa (%) e que erro ela revela."""

    text: str
    score: int
    error: str | None = None  # código de errors.json; vazio só na resposta certa

    def __post_init__(self) -> None:
        if self.score == 100 and self.error is None:
            return
        if not 0 <= self.score < 100 or self.error not in ERRORS:
            raise ValueError(f"'{self.text}': use score de 0 a 99 e um erro de errors.json")


@dataclass
class Question:
    id: str
    skill: str
    type: str
    cefr_level: str
    difficulty: float
    topic: str                        # assunto, usado na lista "o que estudar"
    prompt: str                       # "___" marca a lacuna
    answer: str
    explanation: str
    passage: str | None = None
    hint: str | None = None           # dica exibida abaixo da frase
    options: list[Choice] | None = None
    accepted_answers: list[str] = field(default_factory=list)    # também corretas (fill_blank)
    partial_answers: list[Choice] = field(default_factory=list)  # erros previstos (fill_blank)

    @classmethod
    def from_json(cls, data: dict) -> "Question":
        try:
            data = dict(data)
            for key in ("options", "partial_answers"):
                if data.get(key):
                    data[key] = [Choice(**choice) for choice in data[key]]
            return cls(**data)
        except (TypeError, ValueError) as error:
            raise ValueError(f"questions.json, questão {data.get('id', '?')}: {error}") from None

    def __post_init__(self) -> None:
        for name, allowed in (("skill", SKILLS), ("type", TYPES), ("cefr_level", LEVELS)):
            if getattr(self, name) not in allowed:
                raise ValueError(f"'{name}' deve ser um destes: {', '.join(allowed)}")
        if self.type == "multiple_choice":
            if not self.options or len(self.options) < 2:
                raise ValueError(f"múltipla escolha exige ao menos 2 opções")
            if [o.text for o in self.options if o.score == 100] != [self.answer]:
                raise ValueError(f"só a opção igual a 'answer' deve ter score 100")
        if self.skill in ("reading", "audio") and not self.passage:
            raise ValueError(f"questões de {self.skill} exigem 'passage'")
        if self.type == "fill_blank" and self.prompt.count("___") != 1:
            raise ValueError(f"preenchimento exige uma lacuna '___' em 'prompt'")

    @property
    def guess_chance(self) -> float:
        return 1 / len(self.options) if self.options else 0.0

    @property
    def wrong_scores(self) -> list[int]:
        """As % que uma resposta errada pode receber nesta questão."""
        if self.options:
            return [o.score for o in self.options if o.score < 100]
        return [0, *(p.score for p in self.partial_answers)]

    def grade(self, user_answer: str) -> tuple[int, str | None]:
        """Devolve (% de acerto, código do erro)."""
        given = normalize(user_answer)
        if not given:
            return 0, None
        if given in {normalize(a) for a in [self.answer, *self.accepted_answers]}:
            return 100, None
        for choice in self.options or self.partial_answers:
            if normalize(choice.text) == given:
                return choice.score, choice.error
        if self.type == "fill_blank" and is_typo(given, normalize(self.answer)):
            return TYPO_SCORE, "spelling"
        return 0, "context"


def is_typo(given: str, answer: str) -> bool:
    """Uma letra a mais, a menos, trocada ou fora de ordem. Só em palavras de 4+ letras."""
    if len(answer) < 4 or given == answer:
        return False
    start = 0
    while start < min(len(given), len(answer)) and given[start] == answer[start]:
        start += 1
    a, b = given[start:], answer[start:]
    while a and b and a[-1] == b[-1]:
        a, b = a[:-1], b[:-1]
    return max(len(a), len(b)) <= 1 or (len(a) == 2 and a == b[::-1])


def normalize(text: str) -> str:
    """Ignora maiúsculas, espaços extras, pontuação final e tipo de apóstrofo."""
    text = text.replace("\u2019", "'").replace("\u2018", "'").lower()
    return re.sub(r"\s+", " ", text).strip().rstrip(".!?,;").strip()


def load_questions(path: Path) -> list[Question]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    questions = [Question.from_json(item) for item in raw]
    if len({q.id for q in questions}) != len(questions):
        raise ValueError("questions.json contém ids repetidos")
    for skill in SKILLS:
        # Cobre o pior sorteio: todas as vagas livres na mesma habilidade.
        needed = TOTAL_QUESTIONS - MIN_PER_SKILL * (len(SKILLS) - 1)
        if sum(q.skill == skill for q in questions) < needed:
            raise ValueError(f"questions.json precisa de ao menos {needed} questões de {skill}")
    return questions


# --------------------------------------------------------------------------- #
# Estimativa de nível
# --------------------------------------------------------------------------- #
@dataclass
class Item:
    """Uma questão já apresentada ao aluno."""

    question: Question
    user_answer: str | None = None  # None = em branco; "" = "não sei"
    unsure: bool = False            # o aluno marcou que está em dúvida

    @property
    def answered(self) -> bool:
        return self.user_answer is not None

    @property
    def score(self) -> int:
        return self.question.grade(self.user_answer or "")[0]

    @property
    def error(self) -> str | None:
        return self.question.grade(self.user_answer or "")[1]

    @property
    def correct(self) -> bool:
        return self.score == 100


def p_correct(theta: float, question: Question) -> float:
    """Probabilidade de um aluno com habilidade theta acertar a questão."""
    logistic = 1 / (1 + math.exp(-DISCRIMINATION * (theta - question.difficulty)))
    return question.guess_chance + (1 - question.guess_chance) * logistic


def p_answer(theta: float, item: Item) -> float:
    """Probabilidade da resposta dada, conforme a % da alternativa escolhida."""
    p = p_correct(theta, item.question)
    if item.correct:
        return p
    if not item.user_answer:  # "não sei"
        return 1 - p
    distance = DISTRACTOR_WEIGHT * (theta - item.question.difficulty) / 100
    pull = sum(math.exp(score * distance) for score in item.question.wrong_scores)
    return (1 - p) * math.exp(item.score * distance) / pull


def estimate_theta(
    answers: list[Item], prior_mean: float = START_THETA, prior_sd: float = PRIOR_SD
) -> tuple[float, float]:
    """Retorna (theta, erro padrão) a partir das respostas."""
    weights = []
    for theta in GRID:
        weight = math.exp(-0.5 * ((theta - prior_mean) / prior_sd) ** 2)
        for a in answers:
            weight *= p_answer(theta, a)
        weights.append(weight)

    total = sum(weights)
    mean = sum(t * w for t, w in zip(GRID, weights)) / total
    variance = sum((t - mean) ** 2 * w for t, w in zip(GRID, weights)) / total
    return mean, math.sqrt(variance)


def theta_to_level(theta: float) -> str:
    """Nível mais próximo: 2.5 a 3.49 = B1, 3.5 a 4.49 = B2 etc."""
    index = math.floor(theta + 0.5)
    return LEVELS[min(max(index, 1), len(LEVELS)) - 1]


# --------------------------------------------------------------------------- #
# Sessão
# --------------------------------------------------------------------------- #
def average(scores: list[int]) -> int:
    return round(sum(scores) / len(scores))


class NotAllowed(Exception):
    """Ação que as regras do teste não permitem neste momento."""


@dataclass
class TestSession:
    """Guarda as questões apresentadas, na ordem, e as respostas.

    O aluno pode voltar, trocar respostas e deixar questões em branco até
    finalizar. As questões já apresentadas não mudam; a dificuldade das próximas
    segue as respostas atuais.
    """

    bank: list[Question]
    total: int = TOTAL_QUESTIONS
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    items: list[Item] = field(default_factory=list)
    position: int = 1  # questão aberta; total + 1 = tela de conferência
    finished: bool = False

    def __post_init__(self) -> None:
        self.skill_order = self._draw_skills()
        if not self.items:
            self.go_to(1)

    def to_dict(self) -> dict:
        """O que precisa ser guardado para continuar o teste depois."""
        return {
            "id": self.id,
            "total": self.total,
            "skill_order": self.skill_order,
            "position": self.position,
            "finished": self.finished,
            "items": [[i.question.id, i.user_answer, i.unsure] for i in self.items],
        }

    @classmethod
    def from_dict(cls, bank: list[Question], data: dict) -> "TestSession":
        questions = {q.id: q for q in bank}
        items = [Item(questions[qid], answer, unsure) for qid, answer, unsure in data["items"]]
        session = cls(bank=bank, total=data["total"], id=data["id"], items=items,
                      position=data["position"], finished=data["finished"])
        session.skill_order = data["skill_order"]
        return session

    @property
    def answers(self) -> list[Item]:
        return [i for i in self.items if i.answered]

    @property
    def theta(self) -> float:
        return estimate_theta(self.answers)[0]

    @property
    def current(self) -> Item | None:
        return self.items[self.position - 1] if self.position <= self.total else None

    @property
    def missing(self) -> list[int]:
        """Números das questões em branco ou ainda não vistas."""
        seen = [n for n, item in enumerate(self.items, 1) if not item.answered]
        return seen + list(range(len(self.items) + 1, self.total + 1))

    def _draw_skills(self) -> list[str]:
        """Sorteia a ordem das habilidades, com o mínimo garantido de cada uma."""
        order = SKILLS * MIN_PER_SKILL
        order += random.choices(SKILLS, k=self.total - len(order))
        random.shuffle(order)
        return order

    def _draw_question(self) -> Question:
        """Sorteia uma questão inédita entre as que têm dificuldade adequada."""
        skill = self.skill_order[len(self.items)]
        used = {i.question.id for i in self.items}
        theta = self.theta
        gap = {q.id: abs(q.difficulty - theta) for q in self.bank
               if q.skill == skill and q.id not in used}
        # A primeira é sempre B1. Nas pontas da escala, usa as mais próximas.
        reach = max(DRAW_RANGE if self.items else 0, min(gap.values()))
        return random.choice([q for q in self.bank if gap.get(q.id, math.inf) <= reach])

    def save(self, question_id: str, user_answer: str | None, unsure: bool = False) -> None:
        if self.finished:
            raise NotAllowed("O teste já foi finalizado.")
        for item in self.items:
            if item.question.id == question_id:
                item.user_answer = user_answer
                item.unsure = unsure and bool(user_answer)
                return
        raise NotAllowed("Esta questão ainda não foi apresentada.")

    def go_to(self, position: int) -> None:
        """Abre uma questão já vista, a próxima inédita ou a conferência."""
        if self.finished or not 1 <= position <= len(self.items) + 1:
            raise NotAllowed("Não é possível abrir esta questão agora.")
        if len(self.items) < position <= self.total:
            self.items.append(Item(self._draw_question()))
        self.position = position

    def finish(self) -> None:
        if self.missing:
            raise NotAllowed(f"Faltam questões: {self.missing}")
        self.finished = True

    def diagnosis(self, theta: float) -> dict:
        """Onde e como o aluno erra. Os números são as posições das questões no teste."""
        numbered = list(enumerate(self.items, 1))
        patterns: dict[str, dict] = {}
        for number, item in numbered:
            if item.error:
                p = patterns.setdefault(item.error, {**ERRORS[item.error], "lost": 0, "questions": []})
                p["lost"] += 100 - item.score
                p["questions"].append(number)

        def where(test) -> list[int]:
            return [number for number, item in numbered if test(item)]

        return {
            # Primeiro o erro que mais se repete; no empate, o que custou mais pontos.
            "patterns": sorted(patterns.values(), key=lambda p: (-len(p["questions"]), -p["lost"])),
            "sure_wrong": where(lambda i: i.user_answer and not i.correct and not i.unsure),
            "unsure_right": where(lambda i: i.correct and i.unsure),
            "near_miss": where(lambda i: NEAR_MISS <= i.score < 100),
            "dont_know": where(lambda i: i.user_answer == ""),
            "base_gaps": where(lambda i: not i.correct and i.question.difficulty <= theta - 1),
        }

    def result(self) -> dict:
        overall, overall_error = estimate_theta(self.answers)
        by_skill = {}
        for skill in SKILLS:
            answers = [a for a in self.answers if a.question.skill == skill]
            # Poucas questões por habilidade: parte do nível geral e ajusta.
            theta, error = estimate_theta(answers, overall, SKILL_PRIOR_SD)
            by_skill[skill] = {
                "correct": sum(a.correct for a in answers),
                "total": len(answers),
                "score": average([a.score for a in answers]),
                "theta": round(theta, 2),
                "standard_error": round(error, 2),
                "cefr_level": theta_to_level(theta),
            }

        by_level = {}
        for level in LEVELS:
            answers = [a for a in self.answers if a.question.cefr_level == level]
            by_level[level] = {"correct": sum(a.correct for a in answers), "total": len(answers)}

        return {
            "cefr_level": theta_to_level(overall),
            "score_summary": {
                "correct": sum(a.correct for a in self.answers),
                "total": len(self.answers),
                "score": average([a.score for a in self.answers]),
                "theta": round(overall, 2),
                "standard_error": round(overall_error, 2),
                "by_level": by_level,
            },
            "skill_performance": by_skill,
            "diagnosis": self.diagnosis(overall),
            "review": [
                {
                    "id": a.question.id,
                    "skill": a.question.skill,
                    "cefr_level": a.question.cefr_level,
                    "topic": a.question.topic,
                    "passage": a.question.passage,
                    "prompt": a.question.prompt,
                    "user_answer": a.user_answer,
                    "correct_answer": a.question.answer,
                    "correct": a.correct,
                    "score": a.score,
                    "error": ERRORS[a.error]["name"] if a.error else None,
                    "unsure": a.unsure,
                    "options": [{"text": o.text, "score": o.score} for o in a.question.options or []],
                    "explanation": a.question.explanation,
                }
                for a in self.answers
            ],
        }
