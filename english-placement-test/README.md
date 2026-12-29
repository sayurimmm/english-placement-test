# Teste de nível de inglês

Teste adaptativo de 25 questões, sorteadas de um banco de 100, que estima o nível no CEFR, de A1 a C2.

## Rodar no seu computador

Precisa só do Python 3.10 ou mais novo. Não instala mais nada.

```
py rodar.py          (Windows)
python3 rodar.py     (Mac e Linux)
```

O navegador abre sozinho. Os testes em andamento ficam em `data/testes.db`.

## Colocar na internet

O repositório deve ser **privado**: `questions.json` tem as respostas.

**Render:** em "New > Blueprint", escolha o repositório. O `render.yaml` já tem tudo.
O plano grátis serve para testar. Para o público, siga os comentários do arquivo e use
o plano pago com disco: o site não hiberna e os testes em andamento não se perdem.

**Docker** (Railway, Fly.io, VPS):

```bash
docker build -t teste-de-ingles .
docker run -p 8000:8000 -v testes:/data teste-de-ingles
```

| Variável | Para que serve |
| --- | --- |
| `PORT` | Porta do site; a hospedagem costuma definir sozinha |
| `DATA_DIR` | Pasta do `testes.db`; aponte para um disco que não se apaga |

Os testes ficam guardados por 24 horas sem atividade (`KEEP_FOR` em `store.py`) e não
têm nome nem e-mail. Use HTTPS: sem ele, o botão de copiar o relatório não funciona.

## Onde mudar cada coisa

| Quero mudar | Arquivo |
| --- | --- |
| Questões | `questions.json` |
| Tipos de erro e conselhos | `errors.json` |
| Quantidade de questões e ajuste da dificuldade | constantes no topo de `engine.py` |
| O que o site envia ao navegador | `service.py` |
| Onde e por quanto tempo os testes ficam guardados | `store.py` |
| Rotas | `main.py` (FastAPI) e `rodar.py` (servidor simples) |
| Cores e fontes | variáveis no topo de `static/style.css` |
| Descrições dos níveis, instruções e exemplo | `static/texts.js` |
| Textos fixos das telas | `static/index.html` |
| Comportamento das telas | `static/app.js` |
| Áudio | `static/audio.js` e gravações em `static/audio/` |
| Permitir refazer o teste | `ALLOW_RETAKE` no topo de `static/app.js` |

## Acrescentar uma questão

Copie um item de `questions.json` e troque o conteúdo. O `id` não pode se repetir.

- `prompt`: use `___` no lugar da lacuna.
- `hint` (opcional): dica mostrada abaixo da frase.
- `topic`: assunto que aparece em "O que estudar primeiro".
- `passage`: obrigatório em `reading` e `audio`.
- `options`: obrigatório em `multiple_choice`. A ordem é embaralhada para o aluno. Cada
  opção tem `text`, `score` (100 só na certa) e, nas erradas, `error` (código de
  `errors.json`).
- `partial_answers` (opcional): erros previstos em `fill_blank`, no mesmo formato.
- `accepted_answers` (opcional): outras respostas certas em `fill_blank`.

Para uma questão de `audio`, salve a gravação em `static/audio/` com o nome do `id`
(ex.: `b1-aud-3.mp3`). Sem gravação, o navegador lê o `passage` em voz alta, o que
não funciona em todos os aparelhos.

Se algo estiver errado, o servidor não inicia e diz qual questão corrigir.

## Como dar a porcentagem de uma alternativa errada

- 60 a 80: a regra ou a ideia está quase certa, falta um detalhe.
- 30 a 50: acertou o assunto, mas aplicou a regra errada ou entendeu só uma parte.
- 10 a 20: não tem apoio na frase ou no texto.

Evite notas muito altas em todas. Se as erradas valem 90, 85 e 80, quem chuta tudo
passa de 85% e o resultado não separa mais quem sabe de quem não sabe.

## Regras do teste

- Todo teste tem ao menos 5 questões de cada habilidade (`MIN_PER_SKILL`). As outras
  5 vagas são de habilidades sorteadas, e a ordem também.
- Cada questão é sorteada entre as inéditas com dificuldade próxima do nível atual do
  aluno (`DRAW_RANGE`).
- O aluno pode voltar, trocar respostas e deixar questões em branco até finalizar.
- Só dá para finalizar com todas respondidas. "Não sei" conta como resposta.
- Depois de finalizar, o servidor recusa mudanças e o navegador abre sempre no
  resultado. Sem login, quem limpar os dados do navegador consegue começar outro teste.

## Gravações

As vozes foram geradas com o modelo Kokoro 82M v0.19 (licença Apache 2.0).

## Testes

```bash
pip install -r requirements.txt pytest httpx
python -m pytest
```
