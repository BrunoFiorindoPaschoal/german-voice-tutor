"""Resolução de dispositivo de áudio **por nome E host API**.

A regra antiga do projeto era "por nome, nunca por índice", porque conectar ou
desconectar o Bluetooth renumera todos os dispositivos do PortAudio. Medido no
F1.0, ela é insuficiente: o mesmo microfone aparece **quatro vezes**, uma por
host API, com índices diferentes e capacidades **diferentes**.

Medição do `Mikrofon (USB CAMERA)` (F1.0, 2026-08-04):

| host API    | abre a 16 kHz | abre a 48 kHz |
|-------------|---------------|---------------|
| WASAPI      | não (-9997)   | sim           |
| MME         | sim           | sim           |
| DirectSound | sim           | sim           |
| WDM-KS      | não (-9999)   | não (-9999)   |

O `-9997 Invalid sample rate` é o mesmo erro que a saída já dava e que o
diário do projeto documentava: **WASAPI em modo compartilhado não reamostra.** Por isso
não se escolhe host API por acaso, e não se pede uma taxa sem checar antes.

### A preferência da SAÍDA não é a mesma da entrada (F1.4, 2026-08-05)

Medido com o ouvido, no áudio que a sessão 3 gravou, tocado nos dois caminhos:

| host API do `JBL Tune 520BT` | mono a 44,1 kHz |
|------------------------------|-----------------|
| Windows WASAPI (idx 17)      | **inaudível** — distorcido, "filme de terror" |
| MME (idx 6)                  | limpo |

Mesmo fone, mesmo arquivo, mesma taxa. O que muda é só o host API — e o
PortAudio **não avisa**: `is_format_supported(44100, output_channels=1)` devolve
`True` nos dois, e o `open()` sob WASAPI não levanta erro nenhum. O dispositivo
declara 2 canais e sob WASAPI compartilhado o mono não é adaptado; nada disso
aparece como falha, só como som ruim.

Daí duas listas de preferência em vez de uma. **Não unifique.** A entrada
precisa de WASAPI (é lá que o `USB CAMERA` abre a 48 kHz, e a reamostragem para
16 kHz é feita pelo `soxr`, que é o que o baseline §10 usou); a saída precisa
fugir dele.

Custo conhecido e aceito: MME tem latência maior. É assunto da Fase 3, não desta
— e a alternativa medida é não se ouvir a tutora.

### O que a Fase 3 respondeu, e por que as listas continuam duas (F3.3)

A frase acima — "a saída precisa fugir dele" — estava certa no efeito e errada
na causa. Medido em 2026-08-06 pelo `tutor harness audio`, capturando de volta
no endpoint um seno de 440 Hz: **a distorção é de contagem de canais.** WASAPI
mono devolve +25,6 dB de THD+N com o pico em 903 Hz; WASAPI **estéreo** devolve
−72,2 dB e é o mais limpo dos quatro candidatos, contra −64,7 do MME mono.

Com o PP-2 aprovado pelo Bruno, a saída passa a ser estéreo (ver
`tutor/voice/stereo.py`) e o WASAPI vem primeiro. **As duas listas continuam
separadas**, e não por inércia: a de entrada é sobre qual host API abre o
microfone a 48 kHz, a de saída é sobre qual toca limpo. São perguntas
diferentes, com respostas que já divergiram uma vez e podem divergir de novo —
unificá-las apagaria o registro de que a coincidência de hoje é coincidência.
O C-F3-6 exige isso, e `tests/test_voice_devices.py` falha se alguém tentar.

E MME continua **selecionável por config** (`AUDIO_OUTPUT_HOST_API` no `.env`),
como o C-F3-6 também exige. Não é enfeite: se o WASAPI voltar a soar mal numa
máquina diferente ou depois de um update de driver, a volta é uma linha.
"""

from __future__ import annotations

from dataclasses import dataclass

from loguru import logger

#: ENTRADA. WASAPI primeiro: é o caminho nativo, sem a reamostragem opaca do
#: Windows. WDM-KS fica de fora — medido, não abre em taxa nenhuma nesta máquina.
PREFERENCIA_HOST_API_IN = ("Windows WASAPI", "Windows DirectSound", "MME")

#: SAÍDA. WASAPI primeiro **desde o F3.3**, e a ordem não é a mesma da entrada
#: por acaso — é o resultado de uma medição diferente (ver o cabeçalho).
#:
#: A ordem foi invertida em 2026-08-06 com o PP-2 aprovado, e vale SOMENTE
#: porque a saída passou a ser estéreo: em mono, esta primeira posição é a
#: configuração que o harness reprovou com +25,6 dB de THD+N. Quem impede a
#: combinação proibida de existir é `checar_saida()`, logo abaixo — não este
#: comentário.
#:
#: DirectSound fica por último: no harness do bloco 2 ele não entregou nada ao
#: endpoint, nem em mono nem em estéreo, sem levantar erro.
PREFERENCIA_HOST_API_OUT = ("Windows WASAPI", "MME", "Windows DirectSound")

#: A combinação medida como quebrada. Não é uma lista de "evitar": é o que
#: `checar_saida()` recusa, alto, antes de a sessão começar.
COMBINACAO_PROIBIDA = ("Windows WASAPI", 1)


@dataclass(frozen=True)
class Device:
    index: int
    name: str
    host_api: str
    sample_rate: int
    channels: int


class DeviceNotFound(RuntimeError):
    """Dispositivo ausente. Mensagem concreta: lista o que existe de fato."""


class SaidaInaudivel(RuntimeError):
    """A combinação de host API e canais foi MEDIDA como inaudível.

    Existe como exceção porque o PortAudio não avisa: `is_format_supported`
    devolve `True` para WASAPI mono e o `open()` não levanta nada. A sessão
    rodaria inteira, gravaria o áudio, gastaria cota — e o Bruno não entenderia
    uma palavra. Falhar antes de conectar é mais barato que isso.
    """


def checar_saida(dev: Device, canais: int) -> None:
    """Recusa a combinação que o harness do bloco 2 reprovou.

    Chamada antes de abrir o transporte, não depois. O número na mensagem é o
    medido, para que quem a leia possa reproduzi-lo com um comando.
    """
    if (dev.host_api, canais) != COMBINACAO_PROIBIDA:
        return
    raise SaidaInaudivel(
        f"{dev.name!r} sob {dev.host_api} em MONO foi medido como inaudível: "
        "THD+N +25,6 dB, pico em 903 Hz para um seno de 440 Hz, 0,3% da "
        "energia na fundamental (`tutor harness audio`, 2026-08-06). O "
        "PortAudio NÃO recusa esta combinação — por isso ela é recusada aqui.\n"
        "  saídas: AUDIO_OUTPUT_CHANNELS=2 (o padrão, e o mais limpo dos "
        "candidatos: −72,2 dB) ou AUDIO_OUTPUT_HOST_API=MME para voltar ao "
        "caminho das Fases 1 e 2."
    )


def _candidatos(pa, fragment: str, *, entrada: bool) -> dict[str, dict]:
    chave = "maxInputChannels" if entrada else "maxOutputChannels"
    achados: dict[str, dict] = {}
    for i in range(pa.get_device_count()):
        d = pa.get_device_info_by_index(i)
        if d[chave] < 1 or fragment.lower() not in str(d["name"]).lower():
            continue
        api = pa.get_host_api_info_by_index(d["hostApi"])["name"]
        achados.setdefault(api, {"index": i, "info": d})
    return achados


def _suporta(pa, idx: int, rate: int, *, entrada: bool, canais: int = 1) -> bool:
    import pyaudio

    try:
        kw = (
            {"input_device": idx, "input_channels": canais,
             "input_format": pyaudio.paInt16}
            if entrada
            else {"output_device": idx, "output_channels": canais,
                  "output_format": pyaudio.paInt16}
        )
        return bool(pa.is_format_supported(rate, **kw))
    except Exception:
        return False


def resolve(
    fragment: str,
    *,
    entrada: bool,
    taxas_desejadas: tuple[int, ...] = (),
    canais: int = 1,
    host_api: str = "",
) -> Device:
    """Acha o dispositivo e a taxa que ele de fato aceita.

    `host_api`, quando não vazio, ignora a lista de preferência e exige aquele
    host API — é o que o C-F3-6 chama de "MME continua selecionável por config".
    Não encontrar o host API pedido é erro, e não silencioso: cair na
    preferência depois de o usuário ter pedido um caminho específico é a forma
    exata de ele acreditar que mediu uma coisa e ter medido outra.

    `taxas_desejadas` é uma preferência, não uma exigência: se nenhuma passar, o
    dispositivo é devolvido com a taxa **nativa** dele e quem chama reamostra.
    É o desenho certo aqui — na entrada quem reamostra é o `InputResampler` com
    `soxr`, e na saída o próprio `BaseOutputTransport` do Pipecat já reamostra
    (`transports/base_output.py:589-597`). Forçar a taxa no PortAudio seria
    trocar uma reamostragem conhecida por um `-9997`.
    """
    import pyaudio

    pa = pyaudio.PyAudio()
    try:
        achados = _candidatos(pa, fragment, entrada=entrada)
        if not achados:
            chave = "maxInputChannels" if entrada else "maxOutputChannels"
            existentes = sorted({
                str(pa.get_device_info_by_index(i)["name"])
                for i in range(pa.get_device_count())
                if pa.get_device_info_by_index(i)[chave] > 0
            })
            raise DeviceNotFound(
                f"dispositivo de {'entrada' if entrada else 'saída'} "
                f"{fragment!r} não encontrado. Está conectado?\n"
                "  disponíveis: " + " · ".join(existentes)
            )

        preferencia = PREFERENCIA_HOST_API_IN if entrada else PREFERENCIA_HOST_API_OUT
        if host_api:
            if host_api not in achados:
                raise DeviceNotFound(
                    f"{fragment!r} não existe sob o host API {host_api!r}, que "
                    "foi pedido explicitamente por config.\n"
                    "  existe sob: " + " · ".join(sorted(achados))
                )
            preferencia = (host_api,)

        for api in preferencia:
            if api not in achados:
                continue
            idx = achados[api]["index"]
            info = achados[api]["info"]
            nativa = int(info["defaultSampleRate"])
            taxa = next(
                (r for r in taxas_desejadas
                 if _suporta(pa, idx, r, entrada=entrada, canais=canais)),
                nativa,
            )
            dev = Device(
                index=idx, name=str(info["name"]), host_api=api,
                sample_rate=taxa,
                channels=int(info["maxInputChannels" if entrada
                                  else "maxOutputChannels"]),
            )
            logger.info(
                f"áudio {'in' if entrada else 'out'}: {dev.name!r} via {api} "
                f"(idx={dev.index}, {dev.sample_rate} Hz)"
            )
            return dev

        api, achado = next(iter(achados.items()))
        info = achado["info"]
        logger.warning(f"{fragment!r} só existe via {api} — host API não preferida")
        return Device(
            index=achado["index"], name=str(info["name"]), host_api=api,
            sample_rate=int(info["defaultSampleRate"]),
            channels=int(info["maxInputChannels" if entrada
                              else "maxOutputChannels"]),
        )
    finally:
        pa.terminate()
