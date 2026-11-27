"""Captura de volta do que o dispositivo REALMENTE tocou — F3.2.

Isto é o que destravou o bloco 2. Em 2026-08-06 eu tinha registrado que
loopback não era viável nesta máquina, e as duas medidas de qualidade ficaram
marcadas `BLOQUEADA`. **Estava errado, e a correção é específica:**

- `sounddevice.WasapiSettings` deste build realmente não expõe flag de loopback
  (`exclusive`, `auto_convert`, `explicit_sample_format` — só isso), e o
  `Stereomix (Realtek)` realmente capta silêncio, porque não há endpoint de
  render analógico ativo nesta máquina para ele espelhar.
- Mas o `soundcard` (0.4.6, MIT, sem custo) fala WASAPI direto pelo Media
  Foundation e expõe **loopback do próprio endpoint**, inclusive o Bluetooth:
  `all_microphones(include_loopback=True)` devolve o `Kopfhörer (JBL Tune
  520BT)` com `isloopback=True`. Tom de 440 Hz tocado pelo caminho real e
  capturado de volta a RMS 0,239, pico em 439,6 Hz.

## Onde este tap fica, e o que ele NÃO mede

O loopback capta o **mix do endpoint** — depois do motor de áudio do Windows,
do resampler dele e do que o PortAudio escreveu, e **antes** da codificação
A2DP e do decodificador dentro do fone. Ou seja: não mede o elo Bluetooth nem o
que o ouvido do Bruno recebe.

Isso está declarado de propósito, e não invalida a comparação que interessa: o
elo Bluetooth é **o mesmo** nos dois host APIs, então toda diferença entre MME
e WASAPI mora deste lado do tap.

## Duas armadilhas de ordem, medidas na marra

1. **O gravador tem de estar na thread principal.** Numa thread de trabalho o
   `soundcard` devolve `CO_E_NOTINITIALIZED` (0x800401f0) porque só inicializa
   o COM na thread que o importou. Quem vai para a thread de trabalho é a
   *reprodução*.
2. **O stream de saída abre ANTES do gravador.** Na ordem inversa o PortAudio
   WASAPI falha com `-9999` (`WdmSyncIoctl … GLE = 0x00000490`) por conflito de
   endpoint. Com MME não acontece, e é justamente por isso que a ordem errada
   passa despercebida até alguém testar WASAPI.

Nenhuma das duas emite aviso útil. São o mesmo modo de falha de sempre.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

import numpy as np

TAXA = 44100
FREQ_TOM = 440.0
FREQ_RAJADA = 1000.0
LIMIAR_ONSET = 0.05
# Acima disto a fundamental sumiu no meio da distorção. O separador é enorme:
# medido em 2026-08-06, MME dá -53 dB e WASAPI mono dá +25 dB. Qualquer corte
# entre os dois dá o mesmo veredito; -20 dB está longe das duas pontas.
LIMIAR_THDN_DB = -20.0


class LoopbackIndisponivel(RuntimeError):
    """Não há endpoint de loopback para o dispositivo pedido."""


# --------------------------------------------------------------------------
# métricas puras — sem hardware, testáveis
# --------------------------------------------------------------------------


def tom(duracao_s: float, freq: float = FREQ_TOM, amp: float = 0.3,
        canais: int = 1, taxa: int = TAXA) -> np.ndarray:
    """Seno com rampa de 20 ms nas pontas.

    A rampa não é enfeite: o degrau de um seno cortado gera harmônicos que não
    são do dispositivo e entrariam no THD+N como se fossem.
    """
    t = np.arange(int(taxa * duracao_s)) / taxa
    x = amp * np.sin(2 * np.pi * freq * t)
    n = max(int(0.02 * taxa), 1)
    if len(x) > 2 * n:
        j = np.ones(len(x))
        j[:n] = np.linspace(0, 1, n)
        j[-n:] = np.linspace(1, 0, n)
        x = x * j
    x = x.astype(np.float32)
    return np.repeat(x[:, None], canais, axis=1) if canais > 1 else x


def thdn_db(x: np.ndarray, freq: float = FREQ_TOM, taxa: int = TAXA,
            banda_hz: float = 30.0) -> tuple[float, float, float]:
    """(THD+N em dB, pico espectral em Hz, % da energia na fundamental).

    THD+N aqui é *toda* a energia fora da fundamental sobre a da fundamental —
    harmônicos e ruído juntos, que é o que importa para «dá para entender?».
    Mais negativo = mais limpo.
    """
    x = np.asarray(x, dtype=np.float64)
    x = x - x.mean()
    if len(x) < 1024:
        raise ValueError("trecho curto demais para análise espectral")
    e = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    f = np.fft.rfftfreq(len(x), 1 / taxa)
    total = float(e.sum())
    fund = float(e[np.abs(f - freq) <= banda_hz].sum())
    resto = max(total - fund, 1e-20)
    return (
        10 * float(np.log10(resto / max(fund, 1e-20))),
        float(f[int(e.argmax())]),
        100.0 * fund / max(total, 1e-20),
    )


def duracao_acima_do_limiar(x: np.ndarray, taxa: int = TAXA,
                            limiar: float = LIMIAR_ONSET) -> float:
    """Segundos entre o primeiro e o último quadro acima do limiar.

    É o que responde «quanto da fala chegou»: se a rajada durava 1,0 s e só
    0,7 s chegaram ao endpoint, 300 ms se perderam.
    """
    acima = np.abs(np.asarray(x)) > limiar
    if not acima.any():
        return 0.0
    idx = np.flatnonzero(acima)
    return float(idx[-1] - idx[0] + 1) / taxa


# --------------------------------------------------------------------------
# captura — precisa de hardware
# --------------------------------------------------------------------------


def endpoint_de_loopback(nome_contem: str):
    """O microfone de loopback cujo nome contém `nome_contem`."""
    try:
        import soundcard as sc
    except ImportError as exc:  # pragma: no cover - depende do ambiente
        raise LoopbackIndisponivel(
            "o pacote `soundcard` não está instalado; é ele que expõe o "
            "loopback de WASAPI"
        ) from exc
    alvo = nome_contem.casefold()
    for m in sc.all_microphones(include_loopback=True):
        if m.isloopback and alvo in m.name.casefold():
            return m
    disponiveis = [m.name for m in sc.all_microphones(include_loopback=True)
                   if m.isloopback]
    raise LoopbackIndisponivel(
        f"nenhum endpoint de loopback casa com {nome_contem!r}. "
        f"Há: {disponiveis or 'nenhum'}"
    )


def capturar(idx_saida: int, canais: int, reproduzir, segundos: float,
             nome_loopback: str, taxa: int = TAXA,
             blocksize: int = 512) -> tuple[np.ndarray, list[float]]:
    """Grava o endpoint enquanto `reproduzir(stream, marcar)` toca.

    Devolve o áudio capturado e os instantes (perf_counter) que `reproduzir`
    marcou. **A ordem aqui é a que funciona** — ver o docstring do módulo:
    stream de saída primeiro, gravador na thread principal, reprodução na de
    trabalho.
    """
    import sounddevice as sd

    loop = endpoint_de_loopback(nome_loopback)
    st = sd.OutputStream(device=idx_saida, samplerate=taxa, channels=canais,
                         dtype="float32", blocksize=blocksize)
    st.start()
    marcos: list[float] = []
    pronto = threading.Event()
    fim = threading.Event()
    falha: list[BaseException] = []

    def trabalho() -> None:
        pronto.wait()
        try:
            reproduzir(st, lambda: marcos.append(time.perf_counter()))
        except BaseException as exc:  # noqa: BLE001
            falha.append(exc)
        finally:
            fim.set()

    th = threading.Thread(target=trabalho, daemon=True)
    th.start()
    blocos: list[np.ndarray] = []
    try:
        with loop.recorder(samplerate=taxa, channels=1,
                           blocksize=blocksize) as rec:
            rec.record(numframes=blocksize * 4)   # descarta o transiente
            pronto.set()
            limite = time.perf_counter() + segundos
            while not fim.is_set() and time.perf_counter() < limite:
                blocos.append(rec.record(numframes=blocksize)[:, 0])
    finally:
        pronto.set()
        fim.wait(timeout=2.0)
        th.join(timeout=2.0)
        st.stop()
        st.close()
    if falha:
        raise falha[0]
    audio = (np.concatenate(blocos).astype(np.float32) if blocos
             else np.zeros(0, dtype=np.float32))
    return audio, marcos


# --------------------------------------------------------------------------
# medida 2 — inteligibilidade
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Inteligibilidade:
    """A saída sai limpa no caminho real? Medida, não ouvida."""

    rotulo: str
    idx: int
    host_api: str
    canais: int
    taxa: int
    rms: float
    pico_hz: float
    thdn_db: float
    energia_fundamental_pct: float
    limpo: bool
    erro: str | None = None


def inteligibilidade(idx: int, canais: int, nome_loopback: str,
                     rotulo: str = "", taxa: int = TAXA,
                     duracao_s: float = 1.5) -> Inteligibilidade:
    """Toca um seno pelo caminho real e mede quanto dele sobrou no endpoint."""
    import sounddevice as sd

    d = sd.query_devices(idx)
    host = sd.query_hostapis(d["hostapi"])["name"]
    rotulo = rotulo or f"{d['name']} · {host} · {canais}ch"
    sinal = tom(duracao_s, canais=canais, taxa=taxa)

    def reproduzir(st, marcar) -> None:
        time.sleep(0.4)
        marcar()
        st.write(sinal)
        time.sleep(0.3)

    vazio = dict(rotulo=rotulo, idx=idx, host_api=host, canais=canais,
                 taxa=taxa, rms=0.0, pico_hz=0.0, thdn_db=0.0,
                 energia_fundamental_pct=0.0, limpo=False)
    try:
        audio, _ = capturar(idx, canais, reproduzir, duracao_s + 1.2,
                            nome_loopback, taxa)
    except Exception as exc:  # noqa: BLE001
        return Inteligibilidade(**vazio, erro=f"{type(exc).__name__}: {exc}")

    corte = int(0.35 * taxa)
    miolo = audio[corte:-corte] if len(audio) > 2 * corte + 1024 else audio
    if len(miolo) < 1024:
        return Inteligibilidade(**vazio, erro="capturou menos que um quadro útil")
    db, pico, pct = thdn_db(miolo, taxa=taxa)
    return Inteligibilidade(
        rotulo=rotulo, idx=idx, host_api=host, canais=canais, taxa=taxa,
        rms=float(np.sqrt(np.mean(miolo.astype(np.float64) ** 2))),
        pico_hz=pico, thdn_db=db, energia_fundamental_pct=pct,
        limpo=db <= LIMIAR_THDN_DB,
    )


# --------------------------------------------------------------------------
# medida 3 — perda de sílaba (C-F3-8)
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class PerdaDeSilaba:
    """Quanto do começo da fala se perde depois de um vão de silêncio."""

    com_mixer: bool
    espera_s: float
    n: int
    esperado_ms: float
    capturado_ms: list[float]
    perda_mediana_ms: float | None
    erro: str | None = None


def perda_de_silaba(idx: int, canais: int, nome_loopback: str,
                    com_mixer: bool, espera_s: float = 8.0,
                    repeticoes: int = 3, taxa: int = TAXA,
                    duracao_rajada_s: float = 1.0) -> PerdaDeSilaba:
    """Vão de silêncio, depois uma rajada. Quanto da rajada chegou?

    `com_mixer=True` reproduz o que o `KeepAliveMixer` faz: escreve silêncio
    sem parar durante o vão. `False` deixa o stream aberto e ocioso.

    **Esta medida NÃO satisfaz o C-F3-8, e é importante dizer por quê.** O
    loopback capta o mix do endpoint, que fica *antes* do A2DP; a perda que
    motivou o mixer acontece quando o **link Bluetooth** adormece, que é
    *depois* do tap. Medido em 2026-08-06: as duas condições dão a mesma
    coisa, e não porque o mixer seja inútil — porque um `OutputStream` aberto
    do PortAudio já entrega silêncio ao endpoint mesmo sem ninguém escrever,
    então o endpoint nunca seca nas duas condições.

    O que esta função entrega é um **piso**: se aqui já houvesse perda, o
    problema seria anterior ao Bluetooth. Não havendo, o C-F3-8 continua
    exigindo um tap acústico (microfone diante do fone) — o único lugar a
    jusante do A2DP.
    """
    rajada = tom(duracao_rajada_s, freq=FREQ_RAJADA, canais=canais, taxa=taxa)
    esperado_ms = duracao_rajada_s * 1000
    quadro = 1024
    silencio = (np.zeros((quadro, canais), dtype=np.float32) if canais > 1
                else np.zeros(quadro, dtype=np.float32))

    def reproduzir(st, marcar) -> None:
        for _ in range(repeticoes):
            fim = time.perf_counter() + espera_s
            if com_mixer:
                while time.perf_counter() < fim:
                    st.write(silencio)
            else:
                time.sleep(espera_s)
            marcar()
            st.write(rajada)
            time.sleep(0.5)

    total = repeticoes * (espera_s + duracao_rajada_s + 0.9) + 2.0
    vazio = dict(com_mixer=com_mixer, espera_s=espera_s, n=0,
                 esperado_ms=esperado_ms, capturado_ms=[],
                 perda_mediana_ms=None)
    try:
        audio, _ = capturar(idx, canais, reproduzir, total, nome_loopback, taxa)
    except Exception as exc:  # noqa: BLE001
        return PerdaDeSilaba(**vazio, erro=f"{type(exc).__name__}: {exc}")

    # Escrever silêncio sem parar produz cliques de 2 a 20 ms nas emendas dos
    # quadros. Eles não são a rajada; entrar na mediana a puxaria para baixo e
    # inventaria perda onde não há.
    piso = 0.2 * duracao_rajada_s
    duracoes = [d * 1000 for d in _rajadas(audio, taxa) if d >= piso]
    if not duracoes:
        return PerdaDeSilaba(**vazio, erro="nenhuma rajada detectada no endpoint")
    perdas = sorted(max(esperado_ms - d, 0.0) for d in duracoes)
    return PerdaDeSilaba(
        com_mixer=com_mixer, espera_s=espera_s, n=len(duracoes),
        esperado_ms=esperado_ms, capturado_ms=duracoes,
        perda_mediana_ms=perdas[len(perdas) // 2],
    )


def _rajadas(x: np.ndarray, taxa: int = TAXA, limiar: float = LIMIAR_ONSET,
             vao_minimo_s: float = 0.25) -> list[float]:
    """Durações, em segundos, dos trechos contíguos acima do limiar.

    `vao_minimo_s` costura buracos curtos: o A2DP entrega em pacotes e um
    quadro abaixo do limiar no meio da rajada não é o fim dela.
    """
    acima = np.abs(np.asarray(x)) > limiar
    if not acima.any():
        return []
    idx = np.flatnonzero(acima)
    vao = int(vao_minimo_s * taxa)
    saida: list[float] = []
    ini = ant = idx[0]
    for i in idx[1:]:
        if i - ant > vao:
            saida.append(float(ant - ini + 1) / taxa)
            ini = i
        ant = i
    saida.append(float(ant - ini + 1) / taxa)
    return saida
