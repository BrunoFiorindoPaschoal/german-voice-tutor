"""LanguageTool self-hosted — F3.6. Sinal determinístico, e só isso.

O §9 do spec põe o LanguageTool como **primeiro** passo do avaliador, antes do
LLM, com uma razão de uma linha: "determinístico, sem alucinação". Este módulo
é essa etapa, e o cuidado todo está em não deixar a palavra *determinístico*
fazer mais trabalho do que ela aguenta.

### O determinismo do LanguageTool NÃO conserta a incerteza do ASR

Ele é determinístico **sobre o texto que recebe**. O texto que ele recebe é
transcrição — e o baseline §10 mediu que a melhor engine preserva 81,0% dos
erros, com 50% em morfologia. Um erro que o LT aponta sobre uma palavra que o
Whisper inventou é um erro fantasma, apontado com toda a confiança do mundo.

Consequência normativa, e é o coração deste módulo: **o LanguageTool preenche
`source`, nunca `confidence_tier`.** I-2 continua valendo inteiro — morfologia
só vira correção categórica com `engines_agree=1`. Uma sigla de regra não é uma
segunda escuta.

### O que ele NÃO deve apontar, e por que é exclusão e não descuido

O LT foi feito para texto escrito. Quatro das categorias dele são ruído puro
aqui, e são excluídas por decisão, com o motivo gravado em
`config/languagetool_mapping.yaml`:

- `TYPOS` — o Bruno não digita. Um "erro de digitação" numa transcrição é o
  ASR errando, não ele. Contá-lo seria transformar ruído de reconhecimento em
  erro de aluno, que é exatamente o que o §10 inteiro existe para impedir.
- `CASING` — maiúscula de substantivo alemão é ortografia. Quem a decide na
  transcrição é a engine, não quem falou.
- `PUNCTUATION` / `TYPOGRAPHY` — a vírgula é do Whisper.

E a taxonomia do §7 é **fechada e enviesada para B2→C1 de propósito**: não tem
categoria para concordância sujeito-verbo, porque isso é A1/A2 e "polui o
sinal" (spec §7, literal). Um `DE_SUBJECT_VERB_AGREEMENT` do LT portanto **não
tem para onde ir**, e não ter para onde ir é o resultado certo.

### Achado não mapeado é CONTADO, nunca descartado

Todo match do LT vai para `lt_matches`, com `mapped_to` nulo quando não há
categoria. Isso serve a duas coisas: o `tutor eval languagetool --regras`
lista as regras não mapeadas por frequência, o que torna preencher o YAML um
trabalho mecânico em vez de um exercício de adivinhação; e a taxa de não
mapeados é ela mesma um número — se 80% do que o LT acha não couber no §7, o
que isso diz é que o LT está olhando outra coisa, e é melhor saber.

### ESTADO REAL DESTA ENTREGA, sem enfeite

O mapeamento **não foi verificado contra saída real do LanguageTool**, porque
o LT não roda nesta máquina: o Java instalado é 1.8.0_212 e o LanguageTool 6.x
exige Java 17+. O que está escrito é o nível de CATEGORIA do LT (`GRAMMAR`,
`STYLE`, `COLLOQUIALISMS`, …), que é um conjunto pequeno, estável e
documentado; o nível de REGRA vem vazio de propósito, e não preenchido de
memória. Um `rule_id` inventado pareceria mapeamento e não casaria com nada —
pior que a lacuna, porque a lacuna aparece no relatório.

Custo zero está preservado: o LanguageTool é LGPL e roda local. O que falta é
runtime, não licença. Ver o relatório do bloco 6 para as duas saídas.

### C-F3-9

Isto roda em batch, no avaliador, **nunca** no loop de voz. Um teste verifica
que nenhum módulo de `tutor/voice/` importa este arquivo.
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import sqlite3
import typing
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from dataclasses import dataclass

import yaml

from tutor.evaluator.contract import Categoria

#: Onde o mapa vive. Arquivo, e não dicionário no código, pelo mesmo motivo do
#: `anki_mapping.yaml`: é feito para o Bruno editar com a saída real na mão.
MAPPING_PATH = pathlib.Path(__file__).resolve().parents[2] / "config" / \
    "languagetool_mapping.yaml"

#: Timeout do POST. Generoso porque o LT arranca devagar e a conversa já
#: acabou — não há ninguém esperando. Mas finito: pendurar o avaliador num
#: servidor morto seria a falha silenciosa de sempre.
TIMEOUT_S = 30


#: Versão MAIOR testada do servidor, e a versão da API que ela fala. Mesma
#: disciplina do `VERSAO_TESTADA` do AnkiConnect, e pelo mesmo motivo: um
#: servidor que responde com outro contrato não degrada, **aborta**. Aqui o
#: risco concreto é o `rule_id` — o mapa do §9 é indexado por ele, e uma
#: renomeação de regra entre majors transformaria o mapa inteiro em silêncio,
#: não em erro.
VERSAO_MAJOR_TESTADA = 6
API_VERSION_TESTADA = 1

#: Frase de sonda do `lt check`. Precisa ter um erro que QUALQUER versão do LT
#: pega, senão "zero matches" fica ambíguo entre "servidor bom, texto limpo" e
#: "servidor respondendo mas sem as regras de alemão carregadas" — que é
#: exatamente a falha silenciosa que este comando existe para evitar.
SONDA = "Ich habe ein Buch gelest."


class LanguageToolIndisponivel(RuntimeError):
    """O servidor não respondeu. Condição ESPERADA, não crash (§3).

    O avaliador continua sem ele: o LLM é a etapa 2 do §9 e não depende da 1.
    O que NÃO pode acontecer é a etapa 1 falhar em silêncio e a sessão sair
    parecendo que passou pelo LanguageTool.
    """


class LanguageToolProtocoloMudou(RuntimeError):
    """O servidor respondeu, mas não é o contrato que foi medido.

    Distinta de `LanguageToolIndisponivel` de propósito, e a distinção é a
    razão de a classe existir: "fora do ar" é condição esperada e o avaliador
    segue sem o LT; "no ar falando outra coisa" é condição que ninguém mediu, e
    seguir seria produzir `lt_matches` com `rule_id` de um vocabulário
    desconhecido. Um degrada, o outro aborta.
    """


@dataclass(frozen=True)
class Saude:
    """O que o `lt check` conseguiu provar sobre o servidor."""

    url: str
    versao: str
    api_version: int
    premium: bool
    #: Matches na frase-sonda. Zero aqui é REPROVAÇÃO, não aprovação.
    n_matches_sonda: int
    #: Os `rule_id` que a sonda produziu. É a prova de que o alemão carregou.
    regras_sonda: tuple[str, ...]

    @property
    def major(self) -> int:
        return int(self.versao.split(".")[0])


def checar(url: str, *, idioma: str = "de-DE") -> Saude:
    """Diz se o LT está no ar **e falando o contrato medido**. Falha ALTO.

    Três coisas são verificadas, e nenhuma das três é redundante:

    1. **Responde.** Senão `LanguageToolIndisponivel`, que é o caso esperado.
    2. **É a major testada, com a `apiVersion` testada.** Senão
       `LanguageToolProtocoloMudou`. O `rule_id` é a chave do mapa do §9; se o
       vocabulário de regras mudou, o mapa passa a errar em silêncio.
    3. **Acha o erro da frase-sonda.** Um LT que sobe sem o pacote de alemão
       responde `200` com `matches: []` para tudo. Sem esta terceira checagem,
       um servidor mudo passaria por servidor limpo — e a sessão sairia marcada
       como verificada pelo LT tendo passado por nada.
    """
    corpo = urllib.parse.urlencode({
        "text": SONDA, "language": idioma, "enabledOnly": "false",
    }).encode("utf-8")
    req = urllib.request.Request(
        url.rstrip("/") + "/v2/check", data=corpo,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise LanguageToolIndisponivel(
            f"LanguageTool não respondeu em {url}: {type(exc).__name__}. "
            "Suba-o com o comando do FASE-4-FECHAMENTO.md (bloco 2). O "
            "avaliador segue sem ele, mas a sessão fica marcada como NÃO "
            "verificada pelo LT — nunca como verificada e limpa."
        ) from exc

    sw = payload.get("software") or {}
    versao = str(sw.get("version", "?"))
    api = int(sw.get("apiVersion", -1))
    regras = tuple(
        str((m.get("rule") or {}).get("id", "")) for m in payload.get("matches", [])
    )

    saude = Saude(
        url=url, versao=versao, api_version=api,
        premium=bool(sw.get("premium", False)),
        n_matches_sonda=len(regras), regras_sonda=regras,
    )

    if saude.major != VERSAO_MAJOR_TESTADA or api != API_VERSION_TESTADA:
        raise LanguageToolProtocoloMudou(
            f"LanguageTool em {url} responde versão {versao} (apiVersion "
            f"{api}); o testado é {VERSAO_MAJOR_TESTADA}.x / apiVersion "
            f"{API_VERSION_TESTADA}. Isto ABORTA em vez de degradar porque o "
            f"mapa do §9 (`config/languagetool_mapping.yaml`) é indexado por "
            f"`rule_id`: se o vocabulário de regras mudou entre majors, o mapa "
            f"deixa de casar em silêncio e o resultado é 'nenhum apontamento', "
            f"que é indistinguível de 'texto correto'."
        )

    if not regras:
        raise LanguageToolProtocoloMudou(
            f"LanguageTool em {url} está no ar (versão {versao}) mas não achou "
            f"NENHUM erro em {SONDA!r}, que tem um particípio errado. O caso "
            f"típico é o servidor ter subido sem o pacote de {idioma}. "
            f"Um servidor mudo responde 200 com `matches: []` para tudo, e "
            f"isso passaria por 'texto limpo' em toda sessão."
        )

    return saude


@dataclass(frozen=True)
class Match:
    """Um achado do LanguageTool, do jeito que a API v2 o devolve."""

    rule_id: str
    categoria_lt: str
    mensagem: str
    offset: int
    comprimento: int
    trecho: str
    sugestoes: tuple[str, ...] = ()

    @property
    def correcao(self) -> str | None:
        return self.sugestoes[0] if self.sugestoes else None


@dataclass(frozen=True)
class Mapa:
    """O conteúdo de `languagetool_mapping.yaml`, validado."""

    por_regra: dict[str, str]
    por_categoria: dict[str, str]
    excluidas: dict[str, str]

    def mapear(self, m: Match) -> tuple[str | None, str | None]:
        """`(categoria_do_§7, motivo_da_exclusao)`. Os dois nulos = não mapeado.

        Regra vence categoria: o mapa por regra é o que o Bruno preenche com a
        saída real na mão, e ele tem de poder contradizer o palpite grosso do
        nível de categoria sem editar código.
        """
        if m.rule_id in self.por_regra:
            return self.por_regra[m.rule_id], None
        if m.categoria_lt in self.excluidas:
            return None, self.excluidas[m.categoria_lt]
        if m.categoria_lt in self.por_categoria:
            return self.por_categoria[m.categoria_lt], None
        return None, None


def carregar_mapa(path: pathlib.Path = MAPPING_PATH) -> Mapa:
    """Lê e VALIDA o YAML. Categoria fora do §7 é erro, não aviso.

    A taxonomia é fechada por `CHECK` no banco (migration 0004). Um mapa que
    aponte para uma categoria inexistente só falharia no `INSERT`, depois de a
    avaliação inteira ter rodado — e o §9 diz para nunca aplicar parcialmente.
    """
    dados = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    por_regra = dict(dados.get("por_regra") or {})
    por_categoria = dict(dados.get("por_categoria") or {})
    excluidas = dict(dados.get("excluidas") or {})

    # `Categoria` é um `Literal`; `get_args` é o que o torna uma lista sem
    # duplicá-la aqui. Duas listas divergiriam em silêncio, que é o motivo de
    # a `CHECK` de `error_events` e este `Literal` já serem gêmeos declarados.
    validas = set(typing.get_args(Categoria))
    for origem, mapa in (("por_regra", por_regra), ("por_categoria", por_categoria)):
        for chave, categoria in mapa.items():
            if categoria not in validas:
                raise ValueError(
                    f"{path.name}: {origem}[{chave!r}] aponta para "
                    f"{categoria!r}, que não está na taxonomia do §7. "
                    "A lista fechada está em `tutor/evaluator/contract.py`."
                )
    sobrepostas = set(excluidas) & set(por_categoria)
    if sobrepostas:
        raise ValueError(
            f"{path.name}: {sorted(sobrepostas)} está em `excluidas` E em "
            "`por_categoria`. Uma categoria não pode ser ruído e sinal."
        )
    return Mapa(por_regra=por_regra, por_categoria=por_categoria,
                excluidas=excluidas)


# ------------------------------------------------------------------ o servidor

def verificar(texto: str, *, url: str, idioma: str = "de-DE") -> list[Match]:
    """POST em `{url}/v2/check`. `urllib` porque stdlib basta e custa zero.

    Não manda `disabledCategories`: filtrar no servidor esconderia do
    `lt_matches` justamente o que se quer contar. A exclusão é nossa, aqui,
    depois, e fica auditável.
    """
    if not texto.strip():
        return []
    corpo = urllib.parse.urlencode({
        "text": texto, "language": idioma, "enabledOnly": "false",
    }).encode("utf-8")
    req = urllib.request.Request(
        url.rstrip("/") + "/v2/check", data=corpo,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise LanguageToolIndisponivel(
            f"LanguageTool não respondeu em {url}: {type(exc).__name__}. "
            "O avaliador segue sem ele (o LLM é a etapa 2 do §9 e não "
            "depende da 1) — mas a sessão fica marcada como NÃO verificada "
            "pelo LT, e não como verificada e limpa."
        ) from exc
    return [_match(m, texto) for m in payload.get("matches", [])]


def _match(m: dict, texto: str) -> Match:
    off = int(m.get("offset", 0))
    comp = int(m.get("length", 0))
    regra = m.get("rule") or {}
    return Match(
        rule_id=str(regra.get("id", "")),
        categoria_lt=str((regra.get("category") or {}).get("id", "")),
        mensagem=str(m.get("message", "")),
        offset=off,
        comprimento=comp,
        trecho=texto[off:off + comp],
        sugestoes=tuple(
            str(r.get("value", "")) for r in (m.get("replacements") or [])[:3]
        ),
    )


# ------------------------------------------------- a pergunta da variância

@dataclass(frozen=True)
class Sobreposicao:
    """Quanto o LanguageTool e o LLM acham a MESMA coisa.

    É a pergunta que o bloco 6 levanta, e ela importa por uma razão prática: o
    §9 manda passar a saída do LT como contexto para o LLM. Se os dois acharem
    sempre o mesmo, o LT é redundante e só encarece o prompt. Se nunca, um dos
    dois está olhando para outro lugar. O número decide, e não a intuição.

    O casamento é por **trecho**, não por categoria: as duas fontes podem
    classificar o mesmo erro de formas diferentes, e é justamente por isso que
    concordar sobre ONDE está o erro é a pergunta mais informativa.
    """

    n_lt: int
    n_llm: int
    n_ambos: int
    nao_mapeados: int
    excluidos: int

    @property
    def so_lt(self) -> int:
        return self.n_lt - self.n_ambos

    @property
    def so_llm(self) -> int:
        return self.n_llm - self.n_ambos

    @property
    def jaccard(self) -> float | None:
        """Interseção sobre união. `None` quando não há nada dos dois lados —
        zero diria "discordam totalmente", que é afirmação diferente."""
        uniao = self.n_lt + self.n_llm - self.n_ambos
        return self.n_ambos / uniao if uniao else None


def sobrepoe(trecho_lt: str, trecho_llm: str) -> bool:
    """Dois trechos apontam o mesmo erro? Contenção, nos dois sentidos.

    Não é igualdade: o LT marca a palavra (`einer`) e o LLM costuma marcar a
    frase em volta (`in einer Suche`). Exigir igualdade daria interseção zero
    e a conclusão errada de que as duas fontes não concordam nunca — que é
    exatamente o erro que o F2.11 já cometeu uma vez com `evidence_de`.
    """
    a, b = trecho_lt.strip().casefold(), trecho_llm.strip().casefold()
    if not a or not b:
        return False
    return a in b or b in a


def comparar(
    matches: list[tuple[Match, str | None, str | None]],
    trechos_do_llm: list[str],
) -> Sobreposicao:
    """`matches` é `(match, categoria_mapeada, motivo_da_exclusao)`.

    Só entram na conta os achados **mapeados**: comparar o LLM contra ruído de
    pontuação inflaria `so_lt` e faria o LanguageTool parecer estar vendo
    coisas que o LLM perde.
    """
    mapeados = [m for m, cat, _ in matches if cat]
    excluidos = sum(1 for _, cat, motivo in matches if not cat and motivo)
    nao_mapeados = sum(1 for _, cat, motivo in matches if not cat and not motivo)
    ambos = sum(
        1 for m in mapeados if any(sobrepoe(m.trecho, t) for t in trechos_do_llm)
    )
    return Sobreposicao(
        n_lt=len(mapeados), n_llm=len(trechos_do_llm), n_ambos=ambos,
        nao_mapeados=nao_mapeados, excluidos=excluidos,
    )


def regras_nao_mapeadas(
    matches: list[tuple[Match, str | None, str | None]]
) -> list[tuple[str, str, int]]:
    """`(rule_id, categoria_lt, n)` por frequência. O trabalho de preencher o YAML.

    Existe porque o mapa por regra vem vazio: preenchê-lo tem de ser mecânico,
    a partir do que o LT de fato devolve nesta coleção, e não um exercício de
    lembrar siglas.
    """
    c = Counter(
        (m.rule_id, m.categoria_lt)
        for m, cat, motivo in matches if not cat and not motivo
    )
    return [(r, k, n) for (r, k), n in c.most_common()]


# ---------------------------------------------------------------- persistência

def salvar(
    con: sqlite3.Connection, session_id: int, segmento_idx: int,
    matches: list[tuple[Match, str | None, str | None]],
    *, config_label: str | None = None, texto: str | None = None,
) -> None:
    """Grava TODOS os matches, mapeados ou não. Ver o cabeçalho.

    ### F5.14 — de qual texto vieram estes offsets

    `offset_chars` e `length_chars` recortam um texto que mora em
    `asr_transcripts` e que uma reavaliação substitui. Sem `config_label` e
    `texto_hash` não dá para VERIFICAR se a linha ainda casa — só procurar o
    `trecho` por substring em todos os transcripts do segmento, que é
    aproximação. Medido em 2026-08-08, com essa aproximação: 39 de 82 trechos
    já não ocorriam em lugar nenhum.
    """
    hash_txt = (hashlib.sha256(texto.encode("utf-8")).hexdigest()[:16]
                if texto is not None else None)
    with con:
        con.executemany(
            """INSERT INTO lt_matches
               (session_id, segment_idx, rule_id, lt_category, message,
                offset_chars, length_chars, trecho, correction, mapped_to,
                excluded_reason, config_label, texto_hash)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            [(session_id, segmento_idx, m.rule_id, m.categoria_lt, m.mensagem,
              m.offset, m.comprimento, m.trecho, m.correcao, cat, motivo,
              config_label, hash_txt)
             for m, cat, motivo in matches],
        )
