// Textos que mudam conforme a questão ou o resultado.

export const SKILLS = { grammar: "Gramática", vocabulary: "Vocabulário", reading: "Leitura", audio: "Áudio" };

export const LEVELS = {
  A1: "Você entende frases simples e consegue se apresentar.",
  A2: "Você resolve situações de rotina, como fazer compras ou pedir uma informação.",
  B1: "Você se vira em viagens e conversa sobre assuntos que conhece.",
  B2: "Você conversa sem grande esforço e entende a ideia principal de textos difíceis.",
  C1: "Você usa o inglês bem no trabalho e nos estudos, e percebe o que fica nas entrelinhas.",
  C2: "Você entende quase tudo que lê e ouve, e se expressa com precisão.",
};

export function instructionFor({ type, skill }) {
  if (skill === "audio") return "Ouça o áudio e responda.";
  if (skill === "reading") return "Leia o texto e responda.";
  return type === "fill_blank" ? "Escreva a palavra que falta." : "Escolha o que completa a frase.";
}

export const EXAMPLE = {
  prompt: "She ___ coffee every morning.",
  options: ["drink", "drinks", "drinking"],
  answer: "drinks",
  right: "Certo. No teste é assim, mas a correção só aparece no final.",
  wrong: "Quase. Com “she”, o verbo ganha um -s: “drinks”. No teste, a correção só aparece no final.",
};

// Sinais do diagnóstico, na ordem em que aparecem no resultado.
export const SIGNALS = [
  { key: "sure_wrong", name: "Errou sem marcar dúvida", advice: "Você parecia ter certeza. Revise primeiro, porque esse erro passa despercebido." },
  { key: "base_gaps", name: "Errou abaixo do seu nível", advice: "São pontos mais básicos que ficaram para trás." },
  { key: "near_miss", name: "Quase acertou", advice: "A resposta estava perto. Falta um ajuste pequeno." },
  { key: "unsure_right", name: "Acertou na dúvida", advice: "Você já sabe, mas ainda não confia. Pratique mais um pouco." },
  { key: "dont_know", name: "Marcou “Não sei”", advice: "É assunto novo para você." },
];
