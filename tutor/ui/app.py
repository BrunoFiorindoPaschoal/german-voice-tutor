"""As páginas da GUI (redesign 2026-10-25, pedido do Bruno: inglês, sem jargão).

O texto da interface é inglês; o alemão (falas, memória, perfil) continua
alemão. Nada técnico na tela: o que é auditoria (latência, ancoragem, eixos,
pré-voo item a item) ficou no relatório do terminal, `tutor dashboard`.

`servidor.py` continua dono das rotas, dos processos e do canal; este módulo
só desenha. Chama `servidor.<função>` pelo módulo (e não `from … import`)
para que os testes possam trocar `estado_do_processo` e companhia.
"""

from __future__ import annotations

import re
import urllib.parse

from tutor.ui import dashboard, estilo, read
from tutor.ui import servidor as S

_e = dashboard._e

#: As páginas, na ordem da barra.
PAGINAS: tuple[tuple[str, str], ...] = (
    ("/", "Home"),
    ("/sessao", "Lesson"),
    ("/pratica", "Practice"),
    ("/memoria", "Memory"),
    ("/historico", "History"),
    ("/perfil", "Profile"),
)
_ICONE = {"/": "casa", "/sessao": "microfone", "/pratica": "chat",
          "/memoria": "livro", "/historico": "relogio", "/perfil": "pessoa"}

#: Os três formatos de aula.
MODOS = (
    ("livre", "chat", "Free conversation",
     "Pick up where you left off. She corrects up to three mistakes a turn."),
    ("dois_blocos", "gramatica", "Grammar + conversation",
     "A short grammar drill, then a conversation."),
    ("missao", "alvo", "Mission + conversation",
     "Role-play a real-life situation, then talk it over."),
)
NOME_DO_MODO = {f: t for f, _, t, _ in MODOS}
_STATUS = {"evaluated": "Reviewed", "completed": "Not reviewed yet",
           "aborted": "Stopped early", "running": "In progress"}

#: A taxonomia do avaliador (CHECK de `error_events`, 0004), em inglês.
CATEGORIA = {
    "adjektivdeklination": "Adjective endings", "genus": "Gender",
    "kasus_rektion": "Case", "wechselpraeposition": "Two-way prepositions",
    "praepositionalverb": "Verbs with prepositions",
    "verbstellung": "Verb position", "konjunktiv": "Subjunctive",
    "genitiv": "Genitive", "kollokation": "Word combinations",
    "modalpartikel": "Modal particles", "konnektor": "Connectors",
    "register": "Register", "nominalstil": "Nominal style",
    "wortstellung_information": "Word order", "lexikalische_luecke":
    "Missing word", "umschreibung": "Paraphrase", "lusismus": "Portuguese "
    "influence",
}


def _modo(f: str | None) -> str:
    return NOME_DO_MODO.get(f or "", f or "—")


def _status(s: str | None) -> str:
    return _STATUS.get(s or "", (s or "—").capitalize())


def _q(reveal: bool, **extra) -> str:
    """A query string de um link interno, levando o `reveal=0` adiante."""
    itens = {**extra, **({} if reveal else {"reveal": "0"})}
    return ("?" + urllib.parse.urlencode(itens)) if itens else ""


def _data(iso: str | None) -> str:
    return (iso or "")[:10] or "—"


# --------------------------------------------------------------- esqueleto
#: Lê o tema salvo ANTES de pintar (vai no <head>: dentro da nav, depois do
#: h1, a tela piscava) e diz no botão qual tema está valendo. Inline: zero rede.
_JS_TEMA = (
    "<script>(function(){var r=document.documentElement;"
    "try{var t=localStorage.getItem('tema');if(t)r.dataset.tema=t}catch(e){}"
    "function esc(){return r.dataset.tema?r.dataset.tema==='escuro'"
    ":matchMedia('(prefers-color-scheme: dark)').matches}"
    "function pintar(){var b=document.getElementById('tema-txt');"
    "if(b)b.textContent=esc()?'Theme: dark':'Theme: light'}"
    "window.alternarTema=function(){var n=esc()?'claro':'escuro';"
    "r.dataset.tema=n;try{localStorage.setItem('tema',n)}catch(e){}pintar()};"
    "document.addEventListener('DOMContentLoaded',pintar)})();</script>")


def nav(atual: str, reveal: bool) -> str:
    q = "" if reveal else "?reveal=0"
    itens = "".join(
        f'<a href="{href}{q}"{" aria-current=\"page\"" if href == atual else ""}>'
        f'{estilo.icone(_ICONE[href], 18)}{rotulo}</a>'
        for href, rotulo in PAGINAS)
    alterna = (
        f'<a href="{atual}?reveal=0">{estilo.icone("olho-cortado", 18)}'
        f'Hide German</a>' if reveal else
        f'<a href="{atual}">{estilo.icone("olho", 18)}Show German</a>')
    tema = (f'<button type="button" onclick="alternarTema()" '
            f'title="Switch light or dark theme">'
            f'{estilo.icone("lua", 18)}<span id="tema-txt">Theme</span></button>')
    return (f'<nav class="barra" aria-label="Pages">'
            f'<a class="marca" href="/{q}"><span class="marca-logo">'
            f'{estilo.icone("chat", 16)}</span>German Tutor</a>'
            f'{itens}<span class="espaco"></span>'
            f'<div class="rodape">{alterna}{tema}</div></nav>')


def envelope(titulo: str, reveal: bool, caminho: str, corpo: str,
             css: str = "", script: str = "", sub: str = "") -> str:
    selo = ('' if reveal else
            '<span class="chip">German hidden</span>')
    sub = (f'<p class="sub">{sub} {selo}</p>' if (sub or selo) else "")
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>German Tutor — {_e(titulo)}</title>'
        f'<style>{dashboard._CSS}{_CSS_APP}{css}</style>{_JS_TEMA}</head>'
        f'<body data-reveal="{"1" if reveal else "0"}">'
        # nav antes do h1: no desktop ela é fixa e tanto faz; no celular o
        # menu vem primeiro, como em qualquer app.
        + nav(caminho, reveal) + f'<h1>{_e(titulo)}</h1>{sub}' + corpo
        + (f'<script>{script}</script>' if script else "")
        + '</body></html>')


def pagina_aviso(titulo: str, mensagem: str, detalhe: str = "",
                 voltar: str = "/") -> str:
    """O que o navegador mostra quando um botão não deu certo."""
    extra = (f'<details><summary class="den">Details</summary>'
             f'<pre class="mono den">{_e(detalhe)}</pre></details>'
             if detalhe else "")
    return envelope(
        titulo, True, voltar,
        f'<div class="cartao">{estilo.estado("erro", mensagem)}{extra}'
        f'<p><a class="botao" href="{voltar}">Go back</a></p></div>')


# ------------------------------------------------------- Korrektur e balões
#: A «Kleine Korrektur» (v10.x): do rótulo até o fim da frase que segue a
#: forma certa entre aspas. Sobre texto JÁ escapado (`"` vira `&quot;`). O
#: JS da aula usa a mesma expressão.
KORREKTUR = re.compile(r'Kleine Korrektur:\s*„.*?(?:“|&quot;)[^.!?]*[.!?]?')


def destacar_korrektur(escapado: str) -> str:
    return KORREKTUR.sub(lambda m: f'<span class="korrektur">{m.group(0)}'
                                   f'</span>', escapado)


def baloes(linhas: list[dict]) -> str:
    """A conversa em balões: você à direita, ela à esquerda. Um turno cortado
    mostra o que ela ia dizer."""
    partes = []
    for l in linhas:
        aluno = l["speaker"] == "user"
        texto = _e(l["text_live"])
        cortada = (f'<span class="cortada"> — cut off; she was going to say: '
                   f'{_e(l["texto_nao_falado"] or "")}</span>'
                   if l["interrompida"] else "")
        partes.append(
            f'<div class="balao {"balao-aluno" if aluno else "balao-tutora"}">'
            f'<span class="quem">{"You" if aluno else "Tutor"}</span>'
            f'{texto if aluno else destacar_korrektur(texto)}{cortada}</div>')
    return f'<div class="conversa">{"".join(partes)}</div>'


# -------------------------------------------------------------------- home
def _kpi(rotulo: str, valor, sub: str) -> str:
    return (f'<div class="cartao kpi"><h2 class="rotulo">{_e(rotulo)}</h2>'
            f'<div class="num">{valor}</div><div class="den">{sub}</div></div>')


def _kpis(sess: list[dict]) -> str:
    feitas = [x for x in sess if x["status"] != "aborted"]
    avaliadas = [x for x in sess if x["status"] == "evaluated"]
    ultima = feitas[-1] if feitas else None
    total_s = sum(x["duration_s"] or 0 for x in feitas)
    if avaliadas:
        media = sum(x["n_erros"] for x in avaliadas) / len(avaliadas)
        erros = _kpi("Mistakes per lesson", f"{media:.1f}",
                     f"average over {len(avaliadas)} reviewed "
                     f"lesson{'s' if len(avaliadas) != 1 else ''}")
    else:
        erros = _kpi("Mistakes per lesson", "—", "no lesson reviewed yet")
    dias = dashboard._ha_quantos_dias(ultima["started_at"]) if ultima else "—"
    dias = {"hoje": "today", "ontem": "yesterday"}.get(dias, dias)
    dias = re.sub(r"há (\d+) dias", r"\1 days ago", dias)
    return ('<div class="grade">'
            + _kpi("Lessons", len(feitas),
                   f"{len(avaliadas)} reviewed" if sess else "none yet")
            + _kpi("Speaking time",
                   dashboard._duracao(total_s)
                   if feitas else "—", "across all lessons")
            + _kpi("Last lesson", dias,
                   _modo(ultima["formato"]) if ultima else "no lesson yet")
            + erros + '</div>')


def lancador(titulo: str = "Start a lesson", extra: str = "") -> str:
    rodando = S.estado_do_processo()["rodando"]
    botoes = "".join(
        f'<button class="modo" type="submit" name="formato" value="{f}"'
        f'{" disabled" if rodando else ""}>'
        f'<span class="modo-icone">{estilo.icone(ic, 22)}</span>'
        f'<b>{t}</b><span>{d}</span></button>'
        for f, ic, t, d in MODOS)
    nota = ('A lesson is in progress. <a href="/sessao">Open it</a>.'
            if rodando else
            'Put your headphones on. We check your microphone and '
            'headphones when you start.')
    return (f'<div class="cartao"><h2>{_e(titulo)}</h2>{extra}'
            f'<form method="post" action="/sessao/iniciar" class="modos">'
            f'{botoes}</form><p class="den">{nota}</p></div>')


def _grafico_de_erros(con) -> str:
    linhas = read.erros(con, so_julgadas=True)
    if not linhas:
        return estilo.estado("vazio", "Your mistakes will show up here once "
                                      "a lesson has been reviewed.")
    sess = sorted({l["session_id"] for l in linhas})
    val = {(l["session_id"], l["category"]): l["n"] for l in linhas}
    total = {c: sum(val.get((x, c), 0) for x in sess)
             for c in {l["category"] for l in linhas}}
    com_erro = sorted((c for c in total if total[c]),
                      key=lambda c: (-total[c], c))
    if not com_erro:
        return estilo.estado("vazio", "No mistakes found in your reviewed "
                                      "lessons.")
    topo = max(val.values()) or 1
    corpo = "".join(
        f'<div class="rot">{_e(CATEGORIA.get(c, c))}'
        f'<small>{total[c]} in total</small></div>'
        + dashboard._svg_barras([(f"#{x}", val.get((x, c), 0)) for x in sess],
                                topo, "mistakes per lesson")
        for c in com_erro)
    return (f'<div class="barras">{corpo}</div>'
            '<p class="den">One bar per reviewed lesson. Longer lessons '
            'naturally have more.</p>')


def _recentes(sess: list[dict], reveal: bool) -> str:
    if not sess:
        return estilo.estado("vazio", "Your lessons will show up here.")
    itens = "".join(
        f'<a href="/historico{_q(reveal, sessao=x["id"])}">'
        f'<span>{_e(_data(x["started_at"]))} · {_e(_modo(x["formato"]))}'
        f'<br><small class="den">'
        f'{dashboard._duracao(x["duration_s"]) if x["duration_s"] else "—"}'
        f'</small></span><span class="chip">{_e(_status(x["status"]))}</span></a>'
        for x in list(reversed(sess))[:5])
    return f'<nav class="lista-sessoes" aria-label="Recent lessons">{itens}</nav>'


def pagina_inicio(con, reveal: bool) -> str:
    sess = read.sessoes(con)
    corpo = (_kpis(sess) + lancador()
             + '<div class="dividido lado">'
             + f'<div class="cartao"><h2>Mistakes by type</h2>'
               f'{_grafico_de_erros(con)}</div>'
             + f'<div class="cartao"><h2>Recent lessons</h2>'
               f'{_recentes(sess, reveal)}</div></div>')
    return envelope("Welcome back", reveal, "/", corpo)


# ------------------------------------------------------------------ aula
_CSS_APP = """
kbd { font-family: var(--fonte-num); font-size: .9em; border: 1px solid
  var(--linha); border-bottom-width: 2px; border-radius: 4px; padding: 0 .3em }
.aviso-alvo { margin: var(--e-4) 0; padding: var(--e-4);
  background: var(--leg); border: 2px solid var(--leg-borda);
  border-radius: var(--r-md); font-size: var(--t-lg); line-height: 1.4;
  font-weight: 600; color: var(--tinta) }
.botao-destaque { box-shadow: 0 0 0 3px var(--leg-borda) }
.aula-topo { position: sticky; top: 0; z-index: 5 }
.aula-topo-linha { display: flex; flex-wrap: wrap; align-items: center;
  gap: var(--e-3) }
.aula-topo-linha .espaco { flex: 1 }
.aula-relogio { font-size: var(--t-lg); font-weight: 600 }
.aula-topo p { margin: var(--e-2) 0 0 }
.palco { display: grid; grid-template-columns: 14rem 1fr; gap: var(--e-4);
  align-items: start; margin: var(--e-4) 0 }
@media (max-width: 700px) { .palco { grid-template-columns: 1fr } }
.orb-caixa { text-align: center }
.orb { width: 9rem; height: 9rem; margin: var(--e-4) auto; border-radius: 50%;
  background: radial-gradient(circle at 35% 30%, var(--caixa-3), var(--caixa-2));
  border: 2px solid var(--linha-forte); transition: background .3s, transform .3s }
.orb[data-estado=ouvindo] { background: radial-gradient(circle at 35% 30%,
  var(--aluno), var(--caixa-2)) }
.orb[data-estado=ouvindo][data-aluno="1"] { animation: pulso 1s ease-in-out infinite }
.orb[data-estado=pensando] { border-style: dashed; animation: girar 3s linear infinite }
.orb[data-estado=falando] { background: radial-gradient(circle at 35% 30%,
  var(--realce), var(--realce-suave)); animation: onda .9s ease-in-out infinite }
@keyframes pulso { 50% { transform: scale(1.08) } }
@keyframes onda { 50% { transform: scale(1.12);
  box-shadow: 0 0 0 12px var(--realce-suave) } }
.orb-txt { font-size: var(--t-lg); font-weight: 600; margin: 0 }
.conversa-caixa { min-height: 16rem; max-height: 70vh; overflow-y: auto }
.balao.vivo { border-style: dashed }
.chave[aria-pressed=true] { background: var(--realce-suave);
  border-color: var(--realce); color: var(--realce) }
.cartao > .estado { margin-bottom: var(--e-3) }
/* Profile: o texto gravado aparece inteiro (cresce com o conteúdo onde o
   navegador sabe; senão, 4 linhas e a alça). */
.perfil textarea { width: 100%; field-sizing: content; min-height: 6.5rem;
  resize: vertical }
.chat-entrada { display: flex; gap: var(--e-3); align-items: flex-end;
  margin-top: var(--e-3) }
.chat-entrada textarea { flex: 1; min-height: 3.2rem; resize: vertical;
  font: inherit; padding: var(--e-2) var(--e-3); border-radius: var(--r-md);
  border: 1px solid var(--linha-forte); background: var(--caixa); color: var(--tinta) }
"""


def _processo_que_parou() -> str:
    """Um processo que morreu com erro não pode sair igual a nunca ter havido."""
    proc = S.estado_do_processo()
    if not proc.get("lancou_alguma") or proc["codigo"] in (None, 0):
        return ""
    return ('<div class="cartao">'
            + estilo.estado("erro", "The last lesson stopped unexpectedly.")
            + '<details><summary class="den">Details</summary>'
              f'<pre class="mono den">{_e(proc.get("saida") or "")}</pre>'
              '</details></div>')


def pagina_aula(con, reveal: bool, sessao: int | None) -> str:
    """A sala de aula ao vivo. Sem aula rodando (e sem `?sessao=N`, que é o
    replay de uma gravada), a página é o lançador."""
    rodando = S.estado_do_processo()["rodando"]
    if not rodando and sessao is None:
        # O estado vazio dentro do lançador, e não num cartão à parte que
        # repetia o óbvio logo abaixo dele.
        corpo = (_processo_que_parou()
                 + lancador(extra=estilo.estado(
                     "vazio", "No lesson in progress. Pick one to start.")))
        return envelope("Lesson", reveal, "/sessao", corpo)

    encerrar = (
        '<button id="btn-encerrar" class="botao botao-perigo" type="button">'
        + estilo.icone("parar", 18) + 'End lesson</button>' if rodando else "")
    legenda = (
        '<button id="btn-legenda" class="botao chave" type="button" '
        'aria-pressed="false" accesskey="l" title="Shortcut: L">'
        + estilo.icone("olho", 18) +
        '<span id="btn-legenda-txt">Subtitles</span></button>'
        if rodando else "")
    topo = (
        '<header class="cartao aula-topo"><div class="aula-topo-linha">'
        '<span class="chip chip-realce" id="h-modo">—</span>'
        '<span class="mono aula-relogio" id="h-relogio">--:--</span>'
        '<span class="chip" id="h-conexao">Connecting…</span>'
        '<span class="chip" id="h-tarefa" hidden></span>'
        '<span class="espaco"></span>' + legenda + encerrar + '</div>'
        '<p class="den" id="encerrar-estado"></p>'
        '<p class="den" id="legenda-estado"></p>'
        '<p class="den abaixo" id="perdas" hidden></p></header>')
    palco = (
        '<div class="palco"><div class="orb-caixa">'
        '<div id="orb" class="orb" data-estado="nenhum" data-aluno="0" '
        'aria-hidden="true"></div>'
        '<p id="orb-txt" class="orb-txt" role="status">Connecting…</p></div>'
        '<div class="cartao conversa-caixa">'
        '<div id="carregando">'
        + estilo.estado("carregando", "Waiting for the lesson to start…") +
        '</div><div id="vazio" hidden>'
        + estilo.estado("vazio", "Nothing said yet.") +
        '</div><div id="conversa" class="conversa" aria-live="polite"></div>'
        '</div></div>')
    memoria = (
        '<div id="memoria-fim" class="cartao" hidden>'
        '<h2 class="rotulo">Lesson notes</h2>'
        '<div id="mem-gerando" hidden>'
        + estilo.estado("carregando", "Saving your lesson notes…") +
        '</div><p id="mem-txt"></p></div>')
    corpo = (
        # Nasce escondido e vem antes de tudo. `role="alert"`: ele chega no
        # meio de uma conversa em alemão, quando ninguém está lendo a tela.
        '<div id="aviso-objetivos" class="aviso-alvo" role="alert" '
        'aria-live="assertive" hidden></div>'
        + topo + palco + memoria)
    return envelope("Lesson", reveal, "/sessao", corpo, script=JS_AULA)


#: A tela ao vivo. Lê o canal por SSE (`/api/canal`). Regras que vêm de
#: defeitos reais e continuam valendo:
#: - o servidor manda o arquivo INTEIRO a cada conexão: zerar na abertura
#:   (F6.24, 62 eventos viraram 992);
#: - `src.close()` no `fim`, senão o navegador reconecta para sempre;
#: - gravado ≠ ao vivo, e canal caído é dito (nunca tela vazia muda);
#: - o aviso de objetivos é DICA da tutora, persistente, e não encerra nada.
JS_AULA = r"""
const $ = id => document.getElementById(id);
const REVEAL = document.body.dataset.reveal === '1';
const conversa = $('conversa'), orb = $('orb'), orbTxt = $('orb-txt');
const hModo = $('h-modo'), hRelogio = $('h-relogio'), hConexao = $('h-conexao');
const hTarefa = $('h-tarefa'), perdas = $('perdas');
const carregando = $('carregando'), vazio = $('vazio');
const alvo = $('aviso-objetivos');
const btn = $('btn-legenda'), btnTxt = $('btn-legenda-txt');
const legEstado = $('legenda-estado');
const btnFim = $('btn-encerrar'), fimEstado = $('encerrar-estado');
const memFim = $('memoria-fim'), memGerando = $('mem-gerando');
const memTxt = $('mem-txt');
const MODOS = {livre: 'Free conversation', dois_blocos: 'Grammar + conversation',
               missao: 'Mission + conversation'};

let n = 0, ultimoMs = 0, chegouEm = 0, acabou = false, aoVivo = false;
let sessaoSeguida = null, baloeVivo = null, ligada = false;
let objetivosVistos = false;

// O bip do aviso de objetivos. Sem arquivo (não há rota de estático): um
// oscilador. O navegador só deixa tocar depois de um gesto na página.
let audioCtx = null;
function destravarAudio() {
  if (audioCtx) return;
  try {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (AC) audioCtx = new AC();
  } catch (err) { audioCtx = null; }
}
document.addEventListener('pointerdown', destravarAudio, {once: true});
document.addEventListener('keydown', destravarAudio, {once: true});
function bipar() {
  if (!audioCtx) return false;
  try {
    if (audioCtx.state === 'suspended') audioCtx.resume();
    const t = audioCtx.currentTime;
    const osc = audioCtx.createOscillator();
    const g = audioCtx.createGain();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(660, t);
    osc.frequency.setValueAtTime(880, t + 0.13);
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(0.18, t + 0.02);
    g.gain.exponentialRampToValueAtTime(0.0001, t + 0.26);
    osc.connect(g); g.connect(audioCtx.destination);
    osc.start(t); osc.stop(t + 0.28);
    return true;
  } catch (err) { return false; }
}

// Uma passada é sempre uma passada: o servidor reenvia o arquivo inteiro.
function zerarContagens() {
  n = 0; ultimoMs = 0; chegouEm = 0;
  conversa.innerHTML = ''; baloeVivo = null;
  hRelogio.textContent = '--:--';
  hTarefa.hidden = true;
  objetivosVistos = false;
  if (alvo) { alvo.hidden = true; alvo.textContent = ''; }
  if (btnFim) btnFim.classList.remove('botao-destaque');
  pintarVoz(null);
}

function esc(s) {
  return String(s).replace(/[<>&]/g, c => ({'<':'&lt;','>':'&gt;','&':'&amp;'}[c]));
}
function ms(v) {
  if (v === null || v === undefined) return '--:--';
  const s = Math.floor(v / 1000);
  return String(Math.floor(s / 60)).padStart(2, '0') + ':' +
         String(s % 60).padStart(2, '0');
}
// As rotas de `fetch` respondem erro em JSON {erro: ...}.
function motivoDe(t) {
  try { const d = JSON.parse(t); return d.erro || t; } catch (e) { return t; }
}
function conexao(txt, cls) {
  hConexao.textContent = txt;
  hConexao.className = 'chip' + (cls ? ' ' + cls : '');
}

// O orb mostra o evento `voz` e nada além dele: sem evento, não inventa.
const VOZ_TXT = {ouvindo: 'Your turn', pensando: 'Waiting for the tutor',
                 falando: 'Tutor is speaking'};
function pintarVoz(e) {
  const estado = e ? e.estado : 'nenhum';
  orb.dataset.estado = estado;
  orb.dataset.aluno = e && e.aluno ? '1' : '0';
  orbTxt.textContent = !e ? (acabou ? 'Lesson ended'
                              : aoVivo ? 'Connected' : 'Recorded lesson')
    : (e.aluno && estado === 'ouvindo') ? 'Listening to you'
    : (VOZ_TXT[estado] || estado);
}

// A mesma expressão de `app.KORREKTUR`, sobre texto já escapado (`esc` não
// troca aspas, então a de fechamento chega crua).
const KORREKTUR = /Kleine Korrektur:\s*„.*?[“"][^.!?]*[.!?]?/g;
function destacar(t) {
  return t.replace(KORREKTUR, m => '<span class="korrektur">' + m + '</span>');
}
function rolar() {
  const caixa = conversa.parentElement;
  caixa.scrollTop = caixa.scrollHeight;
}
function novoBalao(quem) {
  const d = document.createElement('div');
  d.className = 'balao ' + (quem === 'user' ? 'balao-aluno' : 'balao-tutora');
  return d;
}
// `cego`: a legenda estava desligada e o alemão não saiu do processo.
function textoDoTurno(e) {
  if (e.cego) return '<span class="den">(subtitles off)</span>';
  if (!REVEAL) return '<span class="den">(German hidden)</span>';
  let h = destacar(esc(e.texto || ''));
  if (e.interrompida) h += ' <span class="cortada">[cut off]</span>';
  return h;
}
function balaoDoTurno(e) {
  const quem = e.quem === 'user' ? 'user' : 'tutor';
  const rotulo = '<span class="quem">' + (quem === 'user' ? 'You' : 'Tutor')
    + '</span>';
  if (quem === 'tutor' && baloeVivo) {
    // A legenda vinha crescendo aqui; o turno fechado traz o texto TRUNCADO
    // pela interrupção, que é o que ela de fato disse.
    baloeVivo.classList.remove('vivo');
    baloeVivo.innerHTML = rotulo + textoDoTurno(e);
    baloeVivo = null;
  } else {
    const d = novoBalao(quem);
    d.innerHTML = rotulo + textoDoTurno(e);
    if (quem === 'user' && baloeVivo) conversa.insertBefore(d, baloeVivo);
    else conversa.appendChild(d);
  }
  rolar();
}
function balaoAoVivo(e) {
  if (!REVEAL) return;
  if (!baloeVivo) {
    baloeVivo = novoBalao('tutor');
    baloeVivo.classList.add('vivo');
    baloeVivo.innerHTML = '<span class="quem">Tutor</span><span></span>';
    conversa.appendChild(baloeVivo);
  }
  const corpo = baloeVivo.lastChild;
  if (!e.continua) corpo.textContent = '';
  if (e.texto) corpo.appendChild(document.createTextNode(e.texto));
  rolar();
}
function marcaNaConversa(txt) {
  const d = document.createElement('div');
  d.className = 'balao-marca';
  d.textContent = txt;
  conversa.appendChild(d);
}

// Legendas: o estado do botão vem do evento `span`, ou seja, do que a SESSÃO
// gravou; a tela só pede.
function pintarLegenda(v) {
  ligada = v;
  if (!btn) return;
  btn.setAttribute('aria-pressed', v ? 'true' : 'false');
  btnTxt.textContent = v ? 'Subtitles on' : 'Subtitles off';
}
function pedirLegenda(quero) {
  if (!btn) return;
  btn.disabled = true;
  fetch('/sessao/legenda', {
    method: 'POST',
    headers: {'Content-Type': 'application/x-www-form-urlencoded'},
    body: 'ligada=' + (quero ? '1' : '0')
  }).then(r => r.text().then(t => {
    btn.disabled = false;
    legEstado.textContent = r.ok ? '' : motivoDe(t);
  })).catch(err => { btn.disabled = false; legEstado.textContent = '' + err; });
}
if (btn) {
  btn.addEventListener('click', () => pedirLegenda(!ligada));
  document.addEventListener('keydown', ev => {
    if (ev.key !== 'l' && ev.key !== 'L') return;
    if (ev.metaKey || ev.ctrlKey || ev.altKey) return;
    const t = ev.target.tagName;
    if (t === 'INPUT' || t === 'TEXTAREA' || t === 'SELECT') return;
    ev.preventDefault();
    pedirLegenda(!ligada);
  });
}

// Encerrar: «sinal enviado» não é «acabou». Quem diz que acabou é o `fim`.
if (btnFim) {
  btnFim.addEventListener('click', () => {
    btnFim.disabled = true;
    fimEstado.textContent = 'Ending the lesson…';
    fetch('/sessao/encerrar', {method: 'POST'})
      .then(r => r.text().then(t => {
        fimEstado.textContent = r.ok ? 'Saving your lesson…' : motivoDe(t);
      }))
      .catch(err => { btnFim.disabled = false; fimEstado.textContent = '' + err; });
  });
}

// O relógio anda sozinho só AO VIVO.
setInterval(() => {
  if (!aoVivo || acabou || !chegouEm) return;
  hRelogio.textContent = ms(ultimoMs + (Date.now() - chegouEm));
}, 1000);

// Depois do `fim`: o resumo roda no fim do processo da sessão.
function esperarMemoria() {
  if (sessaoSeguida === null) return;
  memFim.hidden = false;
  fetch('/api/resumo?sessao=' + sessaoSeguida + (REVEAL ? '' : '&reveal=0'))
    .then(r => r.json()).then(d => {
      if (d.gerando) {
        memGerando.hidden = false;
        memTxt.textContent = '';
        setTimeout(esperarMemoria, 2000);
        return;
      }
      memGerando.hidden = true;
      memTxt.innerHTML = d.gravado
        ? 'Saved. ' + esc(d.linha || '') + ' <a href="/memoria'
          + (REVEAL ? '' : '?reveal=0') + '">See memory</a>'
        : 'No notes were saved for this lesson. Very short lessons are '
          + 'not summarized.';
    }).catch(err => {
      memGerando.hidden = true;
      memTxt.textContent = 'Couldn\'t check the lesson notes: ' + err;
    });
}

const src = new EventSource('/api/canal' + location.search);
src.onmessage = ev => {
  const e = JSON.parse(ev.data);
  if (e.tipo === '_canal') {
    zerarContagens();
    sessaoSeguida = e.esperando ? null : e.sessao;
    aoVivo = !!e.ao_vivo;
    // Gravado e ao vivo não podem sair iguais: seguir a sessão anterior como
    // se fosse agora foi o que prendeu a tela na sessão errada (sessão 23).
    if (e.esperando) conexao('Starting…', 'chip-realce');
    else if (e.ao_vivo) conexao('Live', 'chip-realce');
    else conexao('Recorded', '');
    pintarVoz(null);
    return;
  }
  if (e.tipo === '_meta') {
    // Eventos perdidos viram número na tela, nunca silêncio.
    perdas.hidden = !e.perdidos;
    if (e.perdidos) perdas.textContent = e.perdidos + ' live updates were '
      + 'lost. The lesson itself is not affected.';
    return;
  }
  carregando.hidden = true;
  if (n === 0) vazio.hidden = false;
  if (e.t_ms !== null && e.t_ms !== undefined) {
    chegouEm = Date.now();
    if (e.t_ms >= ultimoMs) { ultimoMs = e.t_ms; hRelogio.textContent = ms(e.t_ms); }
  }
  if (e.tipo === 'voz') { pintarVoz(e); return; }
  if (e.tipo === 'inicio') {
    hModo.textContent = MODOS[e.formato] || e.formato || '—';
    if (e.replay) conexao('Replay', '');
  }
  if (e.tipo === 'span') pintarLegenda(!!e.ligada);
  if (e.tipo === 'legenda') { balaoAoVivo(e); return; }
  if (e.tipo === 'turno') { vazio.hidden = true; n += 1; balaoDoTurno(e); }
  if (e.tipo === 'marca') marcaNaConversa(e.bloco === 'aquecimento'
    ? 'Grammar practice' : 'Conversation');
  if (e.tipo === 'tarefa') {
    hTarefa.hidden = false;
    hTarefa.textContent = 'Exercise ' + e.idx + ' of 10';
  }
  if (e.tipo === 'erro' && e.fatal) {
    perdas.hidden = false;
    perdas.textContent = 'The lesson ran into a problem and may stop.';
  }
  if (e.tipo === 'objetivos' && !objetivosVistos) {
    // Dica da tutora, não encerra nada: quem decide parar é o aluno.
    objetivosVistos = true;
    if (alvo) {
      alvo.hidden = false;
      bipar();
      alvo.textContent = 'Your tutor thinks today\'s goals are done. Keep '
        + 'talking, or end the lesson whenever you like.';
    }
    if (btnFim) btnFim.classList.add('botao-destaque');
  }
  if (e.tipo === 'fim') {
    acabou = true;
    // O servidor fecha o fluxo aqui; sem `close()` o navegador reconecta e
    // relê o arquivo do começo, para sempre.
    src.close();
    conexao('Lesson ended', '');
    pintarVoz(null);
    if (fimEstado) fimEstado.textContent = '';
    if (btnFim) btnFim.hidden = true;
    esperarMemoria();
  }
};
src.onerror = () => {
  // Depois do `fim` o servidor fecha de propósito: isso não é queda.
  carregando.hidden = true;
  if (acabou) return;
  conexao('Connection lost', 'abaixo');
  perdas.hidden = false;
  perdas.textContent = 'This page stopped receiving updates. The lesson may '
    + 'still be running. Reload the page.';
};
"""


# ---------------------------------------------------------------- prática
def pagina_pratica(con, reveal: bool) -> str:
    """Fase 3: a mesma tutora, por texto (`tutor sandbox`)."""
    aula = S.estado_do_processo()["rodando"]
    botoes = "".join(
        f'<button class="modo" type="button" data-formato="{f}"'
        f'{" disabled" if aula else ""}>'
        f'<span class="modo-icone">{estilo.icone(ic, 22)}</span>'
        f'<b>{t}</b><span>{d}</span></button>'
        for f, ic, t, d in MODOS)
    aviso = ('<p class="den abaixo">A voice lesson is running. Finish it '
             'before practicing by text.</p>' if aula else "")
    corpo = (
        '<div id="pr-inicio" class="cartao"><h2>Practice by text</h2>'
        '<p>Chat with the same tutor by typing, in German.</p>'
        '<p class="den">It uses the same daily free quota as voice lessons. '
        'Practice chats are kept apart from your lessons: they don\'t '
        'change your lesson memory.</p>'
        + aviso +
        f'<div class="modos">{botoes}</div></div>'
        '<div id="pr-chat" class="cartao" hidden>'
        '<div class="aula-topo-linha"><h2>Practice chat</h2>'
        '<span class="espaco"></span>'
        '<button id="pr-encerrar" class="botao" type="button">'
        + estilo.icone("parar", 18) + 'End practice</button></div>'
        '<div class="conversa-caixa"><div id="pr-conversa" class="conversa" '
        'aria-live="polite"></div></div>'
        '<form id="pr-form" class="chat-entrada">'
        '<textarea id="pr-texto" rows="2" lang="de" '
        'placeholder="Schreib auf Deutsch…" aria-label="Your message"></textarea>'
        '<button id="pr-enviar" class="botao botao-principal" type="submit">'
        'Send</button></form></div>'
        '<p id="pr-estado" class="den" role="status"></p>')
    return envelope("Practice", reveal, "/pratica", corpo, script=JS_PRATICA)


JS_PRATICA = r"""
const $ = id => document.getElementById(id);
const caixa = $('pr-conversa'), entrada = $('pr-texto'), enviar = $('pr-enviar');
const fim = $('pr-encerrar'), estado = $('pr-estado');
const inicio = $('pr-inicio'), chat = $('pr-chat');
const KORREKTUR = /Kleine Korrektur:\s*„.*?[“"][^.!?]*[.!?]?/g;
let historico = [];
try { historico = JSON.parse(sessionStorage.getItem('pratica') || '[]'); }
catch (err) { historico = []; }
function guardar() {
  try { sessionStorage.setItem('pratica', JSON.stringify(historico)); }
  catch (err) {}
}
function esc(s) {
  return String(s).replace(/[<>&]/g, c => ({'<':'&lt;','>':'&gt;','&':'&amp;'}[c]));
}
function desenhar(quem, texto) {
  const d = document.createElement('div');
  d.className = 'balao ' + (quem === 'user' ? 'balao-aluno' : 'balao-tutora');
  const corpo = esc(texto);
  d.innerHTML = '<span class="quem">' + (quem === 'user' ? 'You' : 'Tutor')
    + '</span>' + (quem === 'user' ? corpo : corpo.replace(KORREKTUR,
      m => '<span class="korrektur">' + m + '</span>'));
  caixa.appendChild(d);
  caixa.parentElement.scrollTop = caixa.parentElement.scrollHeight;
}
function balao(quem, texto) {
  historico.push({quem: quem, texto: texto});
  guardar();
  desenhar(quem, texto);
}
function post(url, corpo) {
  return fetch(url, {method: 'POST',
    headers: {'Content-Type': 'application/x-www-form-urlencoded'},
    body: new URLSearchParams(corpo || {})}).then(r => r.json());
}
function modoChat(ativa) { inicio.hidden = ativa; chat.hidden = !ativa; }
function ocupado(sim) { entrada.disabled = sim; enviar.disabled = sim; fim.disabled = sim; }
function falhou(d) { estado.textContent = (d && d.erro) || 'Something went wrong.'; }
const offline = () => { estado.textContent = 'Something went wrong. Is the '
  + 'app still running?'; };

fetch('/api/pratica').then(r => r.json()).then(d => {
  if (d.ativa) { modoChat(true); historico.forEach(x => desenhar(x.quem, x.texto)); }
  else { historico = []; guardar(); modoChat(false); }
}).catch(offline);

document.querySelectorAll('[data-formato]').forEach(b => b.addEventListener(
  'click', () => {
    const todos = document.querySelectorAll('[data-formato]');
    todos.forEach(x => x.disabled = true);
    estado.textContent = 'Starting the chat… this can take up to a minute.';
    post('/pratica/iniciar', {formato: b.dataset.formato}).then(d => {
      todos.forEach(x => x.disabled = false);
      if (!d.ok) { falhou(d); return; }
      historico = []; caixa.innerHTML = '';
      modoChat(true); balao('tutor', d.texto);
      estado.textContent = ''; entrada.focus();
    }).catch(err => { todos.forEach(x => x.disabled = false); offline(); });
  }));

$('pr-form').addEventListener('submit', ev => {
  ev.preventDefault();
  const t = entrada.value.trim();
  if (!t) return;
  balao('user', t);
  entrada.value = '';
  ocupado(true);
  estado.textContent = 'The tutor is writing…';
  // Nunca reenviar sozinho: repetir gastaria a cota duas vezes.
  post('/pratica/falar', {texto: t}).then(d => {
    ocupado(false); entrada.focus();
    if (!d.ok) { falhou(d); return; }
    estado.textContent = '';
    balao('tutor', d.texto);
  }).catch(err => { ocupado(false); offline(); });
});
entrada.addEventListener('keydown', ev => {
  if (ev.key === 'Enter' && !ev.shiftKey) {
    ev.preventDefault();
    $('pr-form').requestSubmit();
  }
});
fim.addEventListener('click', () => {
  ocupado(true);
  estado.textContent = 'Ending the practice chat…';
  post('/pratica/encerrar').then(d => {
    ocupado(false);
    if (!d.ok) { falhou(d); return; }
    historico = []; guardar(); caixa.innerHTML = '';
    modoChat(false);
    estado.textContent = 'Practice ended.';
  }).catch(err => { ocupado(false); offline(); });
});
"""


# ---------------------------------------------------------------- memória
def _abas(nome: str, abas: list[tuple[str, str]]) -> str:
    """Abas em CSS puro (rádio + label). `abas` = [(rótulo, html)], até 5."""
    radios = "".join(
        f'<input type="radio" name="{nome}" id="{nome}-{k}"'
        f'{" checked" if k == 0 else ""}>'
        f'<label for="{nome}-{k}">{_e(rot)}</label>'
        for k, (rot, _) in enumerate(abas))
    paineis = "".join(f'<div class="painel-aba">{html}</div>'
                      for _, html in abas)
    return f'<div class="abas">{radios}{paineis}</div>'


def pagina_memoria(con, reveal: bool) -> str:
    ctx = read.memoria(con, reveal=reveal)
    if not ctx["dossie"] and not ctx["sessoes"]:
        corpo = estilo.estado("vazio", "Your tutor's notes will show up here "
                                       "after your first lesson.")
    else:
        abas = [("About you",
                 '<p class="den">Everything your tutor knows about you, '
                 'updated after each lesson.</p>'
                 f'<div class="cartao texto-longo">{_e(ctx["dossie"])}</div>')]
        for rot, nivel, x in zip(
                ("Last lesson", "The one before", "Two lessons ago"),
                ("in detail", "in short", "in one line"), ctx["sessoes"]):
            abas.append((rot, f'<p class="den">{_e(x["quando"])} · {nivel}</p>'
                              f'<div class="cartao texto-longo">{_e(x["texto"])}'
                              '</div>'))
        versoes = read.dossie_versoes(con, reveal=reveal)[1:]
        historico = "".join(
            f'<details><summary class="den">After lesson #{v["session_id"]} '
            f'· {_e(_data(v["started_at"]))}</summary>'
            f'<div class="cartao texto-longo">{_e(v["texto_de"])}</div></details>'
            for v in versoes) or estilo.estado(
                "vazio", "There's only one version so far.")
        corpo = (_abas("memoria", abas)
                 + '<h2>Earlier versions</h2>' + historico)
    return envelope("Memory", reveal, "/memoria", corpo,
                    sub="What your tutor remembers going into the next lesson.")


# -------------------------------------------------------------- histórico
def painel_de_avaliacao(con, alvo: int) -> str:
    """O botão que gasta cota, com o número de pedidos DENTRO dele. O servidor
    recusa o clique se o número tiver mudado desde o desenho da página."""
    from tutor.evaluator.runner import SessaoNaoAvaliavel

    pendentes = {s["id"] for s in read.sessoes(con)
                 if s["status"] == "completed" and (s["duration_s"] or 0) > 60}
    if alvo not in pendentes:
        return estilo.estado("vazio", "This lesson can't be reviewed (it's "
                                      "too short, or already reviewed).")
    try:
        o = S.orcar_avaliacao(alvo)
    except SessaoNaoAvaliavel:
        # Sem o ramo, «0 pedidos» marcaria a aula como revisada sem medir nada.
        return estilo.estado("vazio", "This lesson can't be reviewed: there's "
                                      "no recorded speech to check.")
    except Exception as e:                                       # noqa: BLE001
        return estilo.estado("erro", "Couldn't prepare the review.",
                             f"{type(e).__name__}: {e}")
    n = o["chamadas_total"]
    return (
        '<form method="post" action="/avaliar">'
        f'<input type="hidden" name="sessao" value="{alvo}">'
        f'<input type="hidden" name="chamadas" value="{n}">'
        f'<button class="botao botao-principal" type="submit">'
        f'Find my mistakes ({n} requests)</button></form>'
        '<p class="den">Uses part of your free AI quota. It runs in the '
        'background; come back in a few minutes.</p>')


def _cartao_de_erros(erros: list[dict]) -> str:
    if not erros:
        return estilo.estado("vazio", "No mistakes found in this lesson.")
    return "".join(
        f'<div class="cartao"><span class="chip chip-realce">'
        f'{_e(CATEGORIA.get(x["category"], x["category"]))}</span>'
        f'<p>«{_e(x["evidence_de"])}»'
        + (f' → <b>{_e(x["correction_de"])}</b>' if x["correction_de"] else "")
        + '</p></div>' for x in erros)


def pagina_historico(con, reveal: bool, sessao: int | None,
                     caminho: str = "/historico") -> str:
    sess = read.sessoes(con)
    if not sess:
        return envelope("History", reveal, caminho,
                        estilo.estado("vazio", "No lessons yet."))
    alvo = sessao or sess[-1]["id"]
    atual = next((x for x in sess if x["id"] == alvo), None)
    lista = "".join(
        f'<a href="{caminho}{_q(reveal, sessao=x["id"])}"'
        f'{" aria-current=page" if x["id"] == alvo else ""}>'
        f'<span>{_e(_data(x["started_at"]))}<br>'
        f'<small class="den">{_e(_modo(x["formato"]))}</small></span>'
        f'<span class="chip">{_e(_status(x["status"]))}</span></a>'
        for x in reversed(sess))
    if atual is None:
        detalhe = estilo.estado("vazio", "That lesson doesn't exist.")
        titulo = "Lesson"
    else:
        linhas = read.transcript(con, alvo, reveal)
        conversa = (baloes(linhas) if linhas else
                    estilo.estado("vazio", "Nothing was recorded in this "
                                           "lesson."))
        if atual["status"] == "evaluated":
            erros = _cartao_de_erros(read.erros_da_sessao(con, alvo, reveal))
        elif atual["status"] == "aborted":
            erros = estilo.estado("vazio", "This lesson stopped early.")
        else:
            erros = painel_de_avaliacao(con, alvo)
        dur = atual["duration_s"]
        detalhe = (
            f'<div class="botoes"><span class="chip chip-realce">'
            f'{_e(_modo(atual["formato"]))}</span>'
            f'<span class="chip">{dashboard._duracao(dur) if dur else "—"}</span>'
            f'<span class="chip">{atual["n_turnos_bruno"]} '
            f'turn{"" if atual["n_turnos_bruno"] == 1 else "s"} from you</span>'
            f'<span class="chip">{_e(_status(atual["status"]))}</span></div>'
            '<div class="dividido lado">'
            f'<div><h3>Conversation</h3>{conversa}</div>'
            f'<div><h3>Mistakes</h3>{erros}</div></div>')
        titulo = f"Lesson on {_data(atual['started_at'])}"
    return envelope(
        "History", reveal, caminho,
        f'<div class="dividido"><div><h2 class="rotulo">Lessons</h2>'
        f'<nav class="lista-sessoes" aria-label="Lessons">{lista}</nav></div>'
        f'<div><h2>{_e(titulo)}</h2>{detalhe}</div></div>')


# ------------------------------------------------------------------ perfil
#: As chaves que o prompt lê (`profile.CHAVES_LIDAS`), com nome de gente.
ROTULO_DO_CAMPO = {
    "formacao": "Education", "vida_alemanha": "Life in Germany",
    "interesses_tecnicos": "Technical interests",
    "interesses_academicos": "Academic interests",
    "interesses_lazer": "Hobbies", "objetivo_carreira": "Career goal",
    "registro": "Speaking style", "lingua_materna": "Native language",
    "objetivo_nivel": "Level goal",
}


def pagina_perfil(con, reveal: bool, gravou: str = "") -> str:
    """Os campos que a tutora lê, um formulário por campo. O valor é alemão."""
    from tutor.state import profile

    atuais = {l["key"]: l for l in read.perfil(con, reveal=reveal)}
    aviso = ""
    if gravou and ":" in gravou:
        chave, _, uso = gravou.partition(":")
        nome = ROTULO_DO_CAMPO.get(chave, chave)
        aviso = ('<p class="den">' + _e(nome) + ' saved.</p>' if uso == "lida"
                 else '<p class="den abaixo">' + _e(nome) + ' saved, but the '
                      'tutor doesn\'t use this field.</p>')

    def _linha(chave: str, rotulo: str, usado: bool) -> str:
        valor = atuais.get(chave, {}).get("value") or ""
        editavel = reveal or not valor
        # aria-label: o h3 não rotula o campo para leitor de tela.
        campo = (f'<textarea name="valor" rows="4" lang="de" '
                 f'aria-label="{_e(rotulo)}">{_e(valor)}</textarea>'
                 if editavel else
                 f'<p class="den">{_e(valor)}</p>')
        return (f'<form method="post" action="/perfil" class="cartao">'
                f'<h3>{_e(rotulo)}</h3>'
                + ('' if usado else '<p class="den abaixo">Not used by the '
                                    'tutor.</p>')
                + f'<input type="hidden" name="chave" value="{_e(chave)}">'
                + campo
                + ('<p><button class="botao" type="submit">Save</button></p>'
                   if editavel else '')
                + '</form>')

    linhas = [_linha(k, ROTULO_DO_CAMPO.get(k, k), True)
              for k in profile.CHAVES_LIDAS]
    linhas += [_linha(k, k, False) for k in atuais
               if k not in profile.CHAVES_LIDAS]
    nota = ("" if reveal else
            '<p class="den">Show German (bottom of the menu) to edit.</p>')
    return envelope("Profile", reveal, "/perfil",
                    aviso + nota + '<h2 class="rotulo">Your details</h2>'
                    f'<div class="grade perfil">{"".join(linhas)}</div>',
                    sub="What your tutor knows about you before the first "
                        "word. Write it in German.")


# ------------------------------------------------------------------ rotas
def pagina_html(caminho: str, con, reveal: bool,
                params: dict[str, list[str]] | None = None) -> str | None:
    params = params or {}

    def _n(nome: str) -> int | None:
        v = (params.get(nome) or [""])[0]
        return int(v) if v.isdigit() else None

    if caminho == "/":
        return pagina_inicio(con, reveal)
    if caminho == "/sessao":
        return pagina_aula(con, reveal, _n("sessao"))
    if caminho == "/pratica":
        return pagina_pratica(con, reveal)
    if caminho == "/memoria":
        return pagina_memoria(con, reveal)
    if caminho in ("/historico", "/transcript"):
        return pagina_historico(con, reveal, _n("sessao"), caminho=caminho)
    if caminho == "/perfil":
        return pagina_perfil(con, reveal, (params.get("gravou") or [""])[0])
    return None
