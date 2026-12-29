// Toca as gravações de static/audio. Se uma questão não tiver gravação, o próprio
// navegador lê o texto em voz alta.

const player = new Audio();
let blobUrl = null;
let run = 0; // muda a cada stop(); eventos de reproduções antigas são ignorados

export function stop() {
  run += 1;
  player.pause();
  if ("speechSynthesis" in window && speechSynthesis.speaking) speechSynthesis.cancel();
}

// Baixa o áudio antes do clique, para tocar na hora. Devolve play(rate, eventos).
export async function prepare({ audio_url: url, passage }) {
  if (!url) return (rate, events) => speak(passage, rate, events);
  const response = await fetch(url);
  if (!response.ok) throw new Error(`Áudio não encontrado: ${url}`);
  const blob = await response.blob();
  return (rate, events) => playRecording(blob, rate, events);
}

function playRecording(blob, rate, { onStart, onEnd, onError }) {
  stop();
  const current = run;
  const ifCurrent = (callback) => () => { if (current === run) callback(); };
  if (blobUrl) URL.revokeObjectURL(blobUrl);
  blobUrl = URL.createObjectURL(blob);
  player.src = blobUrl;
  player.defaultPlaybackRate = rate;
  player.playbackRate = rate;
  player.onended = ifCurrent(onEnd);
  player.play().then(ifCurrent(onStart), ifCurrent(onError));
}

function speak(text, rate, { onStart, onEnd, onError }) {
  stop();
  if (!("speechSynthesis" in window)) return onError();
  const current = run;
  const ifCurrent = (callback) => () => { if (current === run) callback(); };
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = "en-US";
  utterance.voice = speechSynthesis.getVoices().find((v) => v.lang.startsWith("en")) || null;
  utterance.rate = rate;
  utterance.onstart = ifCurrent(onStart);
  utterance.onend = ifCurrent(onEnd);
  utterance.onerror = ifCurrent(onError);
  speechSynthesis.speak(utterance);
}
