// Controla as telas: boas-vindas, teste, conferência e resultado.
import { api, storage } from "./api.js";
import * as audio from "./audio.js";
import { EXAMPLE, LEVELS, SIGNALS, SKILLS, instructionFor } from "./texts.js";

const ALLOW_RETAKE = false; // true mostra "Fazer outro teste" no resultado
const MAX_PLAYS = 2;
const MAX_STUDY_TOPICS = 5;
const MAX_PATTERNS = 4;
const COPY_LABEL = "Copiar relatório para o professor";
const LETTERS = "ABCDEFGH";

const $ = (id) => document.getElementById(id);
// answer: texto escolhido, "" para "não sei" ou null para em branco
// unsure: o aluno marcou que está em dúvida
const state = { sessionId: null, question: null, index: 1, total: 0, answer: null, unsure: false, sending: false };

/* ---------- Apoio ---------- */

// Monta elementos com texto puro, sem innerHTML.
function el(tag, className = "", ...children) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.append(...children);
  return node;
}

function english(node) {
  node.lang = "en";
  return node;
}

function showScreen(name) {
  audio.stop();
  for (const screen of ["welcome", "test", "check", "result"]) $(`screen-${screen}`).hidden = screen !== name;
  window.scrollTo(0, 0);
}

function showError(message = "") {
  $("error").textContent = message;
  $("error").hidden = !message;
  if (message) $("error").scrollIntoView({ block: "center" });
}

// Troca "___" pelo elemento da lacuna.
function sentenceParts(prompt, gap) {
  const [before, after] = prompt.split("___");
  return after === undefined ? [prompt] : [before, gap, after];
}

function renderOptions(container, options, name, onChoose) {
  container.replaceChildren(...options.map((text, i) => {
    const input = el("input");
    Object.assign(input, { type: "radio", name, value: text });
    input.addEventListener("change", () => onChoose(text));
    const letter = el("span", "letter", LETTERS[i]);
    letter.setAttribute("aria-hidden", "true");
    return el("label", "option", input, letter, el("span", "option-text", text));
  }));
}

function fillGap(gap, text) {
  gap.textContent = text;
  gap.classList.toggle("filled", Boolean(text));
}

/* ---------- 1. Boas-vindas ---------- */

function setupWelcome() {
  const gap = el("span", "gap");
  $("example-sentence").replaceChildren(...sentenceParts(EXAMPLE.prompt, gap));
  renderOptions($("example-options"), EXAMPLE.options, "example", (choice) => {
    fillGap(gap, choice);
    $("example-status").textContent = choice === EXAMPLE.answer ? EXAMPLE.right : EXAMPLE.wrong;
  });

  $("test-audio").addEventListener("click", async () => {
    const status = $("audio-check-status");
    const fail = () => { status.textContent = "O som não tocou. Veja o volume do aparelho."; };
    try {
      const play = await audio.prepare({ audio_url: new URL("audio/sound-check.mp3", import.meta.url) });
      play(1, {
        onStart: () => { status.textContent = "Tocando…"; },
        onEnd: () => { status.textContent = "Ouviu a frase? Se não, veja o volume."; },
        onError: fail,
      });
    } catch { fail(); }
  });
}

function goToWelcome(message) {
  storage.clear();
  state.sessionId = null;
  showScreen("welcome");
  showError(message);
  if (!message) document.querySelector("#screen-welcome h1").focus({ preventScroll: true });
}

async function startTest() {
  $("start").disabled = true;
  showError();
  try {
    const data = await api.start();
    storage.clear();
    storage.set("session", data.session_id);
    state.sessionId = data.session_id;
    render(data);
  } catch (error) {
    showError(error.message);
  } finally {
    $("start").disabled = false;
  }
}

/* ---------- 2. Teste ---------- */

function render(data) {
  if (data.finished) {
    // Guardado para a página abrir sempre no resultado, sem refazer o teste.
    if (!ALLOW_RETAKE) storage.set("result", JSON.stringify(data));
    renderResult(data);
  } else if (data.question) {
    renderQuestion(data);
  } else {
    renderCheck(data);
  }
}

function renderQuestion({ question, user_answer: saved, unsure, current_index: index, total, answered }) {
  Object.assign(state, { question, index, total });
  showScreen("test");

  $("position").textContent = index;
  $("total").textContent = `de ${total}`;
  $("skill").textContent = SKILLS[question.skill];
  $("sheet").setAttribute("aria-valuemax", total);
  $("sheet").setAttribute("aria-valuenow", index);
  $("sheet").replaceChildren(...Array.from({ length: total }, (_, i) =>
    el("i", i + 1 === index ? "now" : answered[i] ? "done" : i < answered.length ? "blank" : "")));

  $("instruction").textContent = instructionFor(question);
  $("hint").textContent = question.hint || "";
  $("hint").hidden = !question.hint;

  // A transcrição do áudio só aparece na correção.
  const isAudio = question.skill === "audio";
  $("player").hidden = !isAudio;
  if (isAudio) setupPlayer(question);
  $("passage").hidden = isAudio || !question.passage;
  $("passage").textContent = isAudio ? "" : question.passage || "";

  const typed = question.type === "fill_blank";
  const gap = typed ? gapInput() : el("span", "gap");
  gap.id = "gap";
  $("prompt").replaceChildren(...sentenceParts(question.prompt, gap));
  $("prompt").classList.toggle("question", !question.prompt.includes("___"));

  $("options").hidden = typed;
  $("keys").hidden = typed;
  $("options").setAttribute("aria-label", question.prompt.replace("___", "[blank]"));
  renderOptions($("options"), question.options || [], "option", setAnswer);

  $("back").hidden = index === 1;
  $("next").textContent = index === total ? "Conferir respostas" : "Próxima";
  $("to-check").hidden = answered.length < total || index === total;

  state.unsure = unsure;
  setAnswer(saved);
  if (typed && saved) resizeGap(gap);
  (typed ? gap : $("instruction")).focus({ preventScroll: true });
}

// Único lugar que muda a resposta: mantém alternativa, lacuna e "não sei" de acordo.
function setAnswer(answer) {
  state.answer = answer;
  if (!answer) state.unsure = false;
  $("dont-know").checked = answer === "";
  $("unsure").checked = state.unsure;
  $("unsure").disabled = !answer;
  document.querySelectorAll("input[name=option]").forEach((o) => { o.checked = o.value === answer; });
  const gap = $("gap");
  if (!gap) return;
  if (gap.tagName !== "INPUT") fillGap(gap, answer || "");
  else if (gap.value.trim() !== (answer || "")) gap.value = answer || "";
}

function gapInput() {
  const input = el("input", "gap");
  Object.assign(input, { type: "text", maxLength: 40, spellcheck: false, autocapitalize: "off" });
  input.setAttribute("autocorrect", "off");
  input.setAttribute("aria-label", `Palavra que falta em: ${state.question.prompt.replace("___", "[…]")}`);
  input.addEventListener("input", () => {
    resizeGap(input);
    setAnswer(input.value.trim() || null);
  });
  return input;
}

function resizeGap(input) {
  input.style.width = `${Math.max(6, input.value.length * 0.7 + 1)}em`;
}

// Faz um pedido por vez e trata os erros em comum.
async function send(call) {
  if (state.sending) return;
  state.sending = true;
  showError();
  let data;
  try {
    data = await call();
  } catch (error) {
    if (error.expired) goToWelcome("Este teste expirou. Comece outro.");
    else showError(error.message);
  }
  state.sending = false;
  if (data) render(data);
}

const saveAndGo = (index) =>
  send(() => api.answer(state.sessionId, state.question.id, state.answer, state.unsure, index));

async function setupPlayer(question) {
  const button = $("play");
  const status = $("player-status");
  const speeds = document.querySelectorAll("input[name=speed]");
  const key = `plays:${question.id}`; // o limite vale também ao voltar ou recarregar
  let plays = Number(storage.get(key)) || 0;

  const setPlaying = (playing) => {
    button.disabled = playing || plays >= MAX_PLAYS;
    button.textContent = playing ? "Tocando…" : plays ? "Ouvir de novo" : "Ouvir";
    speeds.forEach((s) => { s.disabled = playing; });
    const left = MAX_PLAYS - plays;
    status.textContent = left > 1 ? `Dá para ouvir ${left} vezes.` : left === 1 ? "Dá para ouvir mais uma vez." : "Limite de 2 vezes usado.";
  };

  button.disabled = true;
  button.textContent = "Carregando…";
  status.textContent = "";

  let play;
  try {
    play = await audio.prepare(question);
  } catch { /* tratado abaixo */ }
  if (state.question !== question) return; // o aluno já mudou de questão

  if (!play) {
    button.disabled = false;
    button.textContent = "Tentar de novo";
    button.onclick = () => setupPlayer(question);
    status.textContent = "O áudio não carregou.";
    return;
  }

  setPlaying(false);
  button.onclick = () => {
    setPlaying(true);
    play(Number(document.querySelector("input[name=speed]:checked").value), {
      onStart: () => { plays += 1; storage.set(key, plays); setPlaying(true); },
      onEnd: () => setPlaying(false),
      onError: () => { setPlaying(false); status.textContent = "Não tocou. Tente de novo."; },
    });
  };
}

function handleShortcut(event) {
  if ($("screen-test").hidden || $("quit-dialog").open || event.ctrlKey || event.metaKey || event.altKey) return;
  if (event.target.matches("input[type=text]")) return;
  const input = document.querySelectorAll("input[name=option]")[LETTERS.indexOf(event.key.toUpperCase())];
  if (!input || event.key.length !== 1) return;
  input.click();
  input.focus();
}

/* ---------- 3. Conferência ---------- */

function renderCheck({ total, answered }) {
  state.question = null;
  showScreen("check");
  const missing = answered.flatMap((done, i) => (done ? [] : [i + 1]));

  $("check-title").textContent = missing.length === 0 ? "Tudo respondido"
    : missing.length === 1 ? "Falta 1 questão" : `Faltam ${missing.length} questões`;
  $("check-text").textContent = missing.length
    ? `Você deixou em branco: ${listOf(missing)}. Responda para poder finalizar. Se não souber, marque “Não sei”.`
    : `As ${total} questões têm resposta. Depois de finalizar, não dá para mudar nada nem refazer o teste.`;

  $("check-list").replaceChildren(...answered.map((done, i) => {
    const button = el("button", done ? "" : "blank", String(i + 1));
    button.type = "button";
    button.setAttribute("aria-label", `Questão ${i + 1}, ${done ? "respondida" : "em branco"}`);
    button.addEventListener("click", () => openQuestion(i + 1));
    return button;
  }));

  $("go-missing").hidden = missing.length === 0;
  $("go-missing").textContent = `Responder a questão ${missing[0]}`;
  $("go-missing").onclick = () => openQuestion(missing[0]);
  $("finish").disabled = missing.length > 0;
  $("check-title").focus({ preventScroll: true });
}

const openQuestion = (index) => send(() => api.open(state.sessionId, index));

const listOf = (numbers) => new Intl.ListFormat("pt-BR").format(numbers.map(String));

/* ---------- 4. Resultado ---------- */

function renderResult(data) {
  const { cefr_level: level, score_summary: score, skill_performance: skills, review } = data;
  showScreen("result");

  fillGap($("result-level"), level);
  $("result-description").textContent = LEVELS[level];
  $("result-summary").textContent =
    `Você acertou ${score.correct} de ${score.total}. Contando o quanto cada erro chegou perto, seu aproveitamento ` +
    `foi de ${score.score}%. É uma estimativa rápida e não vale como certificado.`;

  $("chart").replaceChildren(
    chartHead(level),
    ...Object.entries(skills).map(([skill, result]) => chartRow(SKILLS[skill], result)),
  );

  renderDiagnosis(data.diagnosis);
  $("copy").textContent = COPY_LABEL;
  $("copy").onclick = () => copyReport(data);

  const missed = review.filter((item) => !item.correct);
  const topics = [...new Set(
    [...missed].sort((a, b) => a.cefr_level.localeCompare(b.cefr_level)).map((item) => item.topic),
  )];
  $("study").hidden = topics.length === 0;
  $("study-list").replaceChildren(...topics.slice(0, MAX_STUDY_TOPICS).map((topic) => el("li", "", topic)));

  $("review").replaceChildren(...review.map(reviewItem));
  $("review").classList.remove("only-wrong");
  $("only-wrong").checked = false;
  $("only-wrong-label").hidden = missed.length === 0 || missed.length === review.length;
  $("review-box").open = false;

  $("restart").hidden = !ALLOW_RETAKE;
  $("locked").hidden = ALLOW_RETAKE;

  document.querySelector(".verdict").focus({ preventScroll: true });
}

function chartHead(level) {
  const names = Object.keys(LEVELS).map((name) => el(name === level ? "b" : "span", "", name));
  const head = el("div", "chart-row chart-head", el("span"), el("div", "chart-levels", ...names), el("span"));
  head.setAttribute("aria-hidden", "true");
  return head;
}

function chartRow(name, { score, theta, standard_error: error, cefr_level: level }) {
  // Na escala, 0.5 é o começo do A1 e 6.5 é o fim do C2.
  const percent = (value) => Math.min(Math.max((value - 0.5) / 6, 0), 1) * 100;
  const range = el("span", "range");
  range.style.left = `${percent(theta - error)}%`;
  range.style.right = `${100 - percent(theta + error)}%`;
  const dot = el("span", "dot");
  dot.style.left = `${Math.min(Math.max(percent(theta), 2), 98)}%`;
  return el("div", "chart-row",
    el("span", "chart-name", name),
    el("div", "plot", range, dot),
    el("span", "note", `${level}, ${score}% de acerto`));
}

// Correção como a de um professor: o erro riscado e a resposta certa ao lado.
function reviewItem(item, index) {
  const li = el("li", item.correct ? "was-right" : "");
  li.id = `review-${index + 1}`;
  const verdict = (item.correct ? "certa" : item.user_answer ? `${item.score}% certa` : "“não sei”")
    + (item.unsure ? ", com dúvida" : "");
  li.append(el("p", "note", `Questão ${index + 1}, ${verdict}. ${SKILLS[item.skill]}, nível ${item.cefr_level}.`));
  if (item.passage) li.append(english(el("p", "passage", item.passage)));

  const marks = english(el("span"));
  if (item.correct) {
    marks.append(el("span", "yours", item.user_answer));
  } else {
    if (item.user_answer) marks.append(el("del", "", item.user_answer), " ");
    marks.append(el("ins", "", item.correct_answer));
  }
  li.append(english(el("p", "sentence", ...sentenceParts(item.prompt, marks))));
  if (!item.prompt.includes("___")) {
    marks.className = "whole-answer"; // resposta longa: uma linha para cada
    li.append(marks);
  }
  if (item.error) li.append(el("p", "", el("strong", "", "Tipo de erro: "), item.error));
  li.append(el("p", "", item.explanation));
  if (!item.correct && item.options.length) li.append(scoreList(item));
  return li;
}

// Quanto cada alternativa estava certa.
function scoreList({ options, user_answer: chosen }) {
  const rows = [...options].sort((a, b) => b.score - a.score).map(({ text, score }) =>
    el("li", text === chosen ? "chosen" : score === 100 ? "best" : "",
      el("span", "percent", `${score}%`), english(el("span", "", text))));
  return el("ul", "scores", ...rows);
}

function renderDiagnosis({ patterns, ...signals }) {
  const repeated = patterns.filter((p) => p.questions.length > 1);
  const once = patterns.filter((p) => p.questions.length === 1);
  const shown = (repeated.length ? repeated : once).slice(0, MAX_PATTERNS);
  const others = repeated.length ? once : [];

  $("patterns-intro").textContent = repeated.length
    ? "Estes erros se repetiram. Comece pelo primeiro."
    : once.length ? "Nenhum tipo de erro se repetiu. Estes apareceram uma vez cada e podem ter sido acaso."
      : "Não houve um tipo de erro para mostrar.";
  $("patterns").replaceChildren(...shown.map((p) => el("li", "",
    el("h3", "", p.name),
    el("p", "note", questionLinks(p.questions)),
    el("p", "", p.advice))));
  $("patterns-once").hidden = others.length === 0;
  $("patterns-once").textContent = `Apareceram uma vez só: ${listOf(others.map((p) => p.name.toLowerCase()))}.`;

  const found = SIGNALS.filter(({ key }) => signals[key].length);
  $("signals-box").hidden = found.length === 0;
  $("signals").replaceChildren(...found.flatMap(({ key, name, advice }) => [
    el("dt", "", name),
    el("dd", "", advice, " ", questionLinks(signals[key])),
  ]));
}

// "Questões 3, 8 e 12", em que cada número abre a correção.
function questionLinks(numbers) {
  const parts = new Intl.ListFormat("pt-BR").formatToParts(numbers.map(String)).map(({ type, value }) => {
    if (type !== "element") return value;
    const button = el("button", "jump", value);
    button.type = "button";
    button.addEventListener("click", () => {
      $("review-box").open = true;
      $(`review-${value}`).scrollIntoView({ block: "start" });
    });
    return button;
  });
  return el("span", "", numbers.length > 1 ? "Questões " : "Questão ", ...parts);
}

async function copyReport({ cefr_level: level, score_summary: score, skill_performance: skills, diagnosis, review }) {
  const lines = [
    "Teste de nível de inglês",
    `Nível estimado: ${level}. Acertos: ${score.correct} de ${score.total}. Aproveitamento: ${score.score}%.`,
    "",
    "Por habilidade",
    ...Object.entries(skills).map(([k, s]) => `- ${SKILLS[k]}: ${s.cefr_level}, ${s.score}% (${s.correct} de ${s.total} certas)`),
    "",
    "Tipos de erro (número das questões)",
    ...diagnosis.patterns.map((p) => `- ${p.name}: ${listOf(p.questions)}`),
    "",
    ...SIGNALS.filter(({ key }) => diagnosis[key].length).map(({ key, name }) => `${name}: ${listOf(diagnosis[key])}`),
    "",
    "Respostas erradas",
    ...review.flatMap((r, i) => (r.correct ? [] : [
      `${i + 1}. [${r.cefr_level}, ${r.topic}] ${r.prompt}`,
      `   Respondeu: ${r.user_answer || "não sei"} (${r.score}%). Certa: ${r.correct_answer}`,
    ])),
  ];
  try {
    await navigator.clipboard.writeText(lines.join("\n"));
    $("copy").textContent = "Relatório copiado";
  } catch {
    $("copy").textContent = "Não foi possível copiar";
  }
}

/* ---------- Início ---------- */

$("start").addEventListener("click", startTest);
$("restart").addEventListener("click", () => goToWelcome());
$("quit").addEventListener("click", () => {
  $("quit-dialog").returnValue = ""; // Esc conta como continuar
  $("quit-dialog").showModal();
});
$("quit-dialog").addEventListener("close", () => {
  if ($("quit-dialog").returnValue === "quit") goToWelcome();
});
$("dont-know").addEventListener("change", (event) => setAnswer(event.target.checked ? "" : null));
$("unsure").addEventListener("change", (event) => { state.unsure = event.target.checked; });
$("back").addEventListener("click", () => saveAndGo(state.index - 1));
$("to-check").addEventListener("click", () => saveAndGo(state.total + 1));
$("question-form").addEventListener("submit", (event) => {
  event.preventDefault();
  saveAndGo(state.index + 1);
});
$("finish").addEventListener("click", () => send(() => api.finish(state.sessionId)));
$("only-wrong").addEventListener("change", (event) => {
  $("review").classList.toggle("only-wrong", event.target.checked);
});
document.addEventListener("keydown", handleShortcut);
window.addEventListener("pagehide", audio.stop);

async function init() {
  setupWelcome();
  const result = !ALLOW_RETAKE && storage.get("result");
  if (result) return renderResult(JSON.parse(result));
  const saved = storage.get("session");
  if (!saved) return showScreen("welcome");
  try {
    const data = await api.resume(saved);
    state.sessionId = saved;
    render(data);
  } catch (error) {
    if (error.expired) goToWelcome("O teste anterior expirou. Comece outro.");
    else { showScreen("welcome"); showError(error.message); }
  }
}

init();
