// Comunicação com o servidor e o pouco que fica guardado no navegador.

async function request(url, options) {
  let response;
  try {
    response = await fetch(url, options);
  } catch {
    throw new Error("Sem resposta do servidor. Confira a conexão e tente de novo.");
  }
  if (!response.ok) {
    const error = new Error("O servidor não aceitou o pedido. Recarregue a página para continuar de onde parou.");
    error.expired = response.status === 404;
    throw error;
  }
  return response.json();
}

const post = (url, body) => request(url, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  start: () => post("/api/start", {}),
  resume: (sessionId) => request(`/api/session/${encodeURIComponent(sessionId)}`),
  // answer: texto, "" (não sei) ou null (em branco). goTo: questão a abrir depois.
  answer: (sessionId, questionId, answer, unsure, goTo) =>
    post("/api/answer", { session_id: sessionId, question_id: questionId, user_answer: answer, unsure, go_to: goTo }),
  open: (sessionId, index) => post("/api/open", { session_id: sessionId, go_to: index }),
  finish: (sessionId) => post("/api/finish", { session_id: sessionId }),
};

// localStorage pode estar bloqueado; nesse caso só não dá para retomar o teste.
const PREFIX = "teste-ingles-v4:";
export const storage = {
  get(key) { try { return localStorage.getItem(PREFIX + key); } catch { return null; } },
  set(key, value) { try { localStorage.setItem(PREFIX + key, value); } catch { /* sem armazenamento */ } },
  clear() {
    try {
      Object.keys(localStorage).filter((k) => k.startsWith(PREFIX)).forEach((k) => localStorage.removeItem(k));
    } catch { /* sem armazenamento */ }
  },
};
