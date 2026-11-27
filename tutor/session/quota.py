"""Quota de fala do Bruno, por bloco. Bloco 6.

### O que a métrica é, e o que ela acusa

`palavras do Bruno / palavras do bloco`. **Piso de 60 %.** Abaixo disso a leitura
é fixa e não negociável: **falha do bloco, não do aluno.** O bloco existe para
que ele produza; se ele não produziu, o desenho não elicitou.

A frase não é retórica — ela muda o que se faz com o número. Lida como falha do
aluno, uma quota de 25 % vira "ele estava cansado". Lida como falha do bloco,
vira "a tarefa era responder pergunta aberta e a resposta cabia em cinco
palavras". A segunda é acionável.

### Por que o denominador é palavra e não tempo

Tempo mediria o silêncio, a hesitação e a latência do modelo junto — e a
latência já tem eixo próprio, com variância não caracterizada. Palavra mede
produção. O `hesitation.py` continua sendo o lugar de olhar pausa.

### Instrumentação roda nos DOIS formatos, e o controle já existe

Sessão sem `session_blocks` é tratada como um bloco único de tipo `livre`. É por
isso que o controle sai retroativo, sem gravar uma sessão nova: as sessões 6, 7
e 8 já respondem. Medido — 33,5 %, 22,8 %, 28,8 %. **As três reprovam o piso**,
e é isso que torna o experimento honesto: o piso não foi inventado para o
formato novo passar.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

#: O piso do enunciado. Vive aqui e na `v_quota_fala`; há teste que compara.
#: **Continua valendo para a SESSÃO inteira e para todo bloco que não seja
#: drill.** A decisão 2 da Fase 6 não o mexeu.
PISO_PCT = 60.0

#: Fase 6, decisão 2 — o piso do drill nasce SEM NÚMERO, e isso é o resultado.
#:
#: O `PROPOSTAS-DE-RITMO-DO-BLOCO.md` §3 decompôs a fala do bloco de gramática
#: da sessão 10: **437 palavras da tutora contra 104 dele**, metade delas
#: emissão de tarefa, e **112 palavras são a mesma frase-moldura dita 16 vezes**.
#: As três mudanças de desenho propostas, aplicadas JUNTAS, dão **51,1 %**. Para
#: chegar aos 60 % o Bruno precisaria falar **3,8× mais** do que falou.
#:
#: Isso não é conclusão sobre o bloco, é conclusão sobre o PISO: num drill a
#: tutora enuncia o item e devolve a forma certa, e isso soma mais palavras do
#: que a frase que ele produz. **60 % aplicado a um drill mede a definição de
#: drill.** Sete medições, todas abaixo — e o teto aritmético do desenho atual
#: é ~51 %.
#:
#: Inventar 30 % ou 40 % agora seria fabricar critério. Enquanto for `None`, a
#: quota do bloco de drill **sai como número e sem julgamento**: `aprovado` é
#: `None` e `VEREDITO_ABAIXO` não é dito.
NAO_CALIBRADO = None

#: Piso por tipo de bloco. Ausente = `PISO_PCT`. Só `grammatik` tem piso próprio.
PISO_POR_KIND: dict[str, float | None] = {"grammatik": NAO_CALIBRADO}

#: A razão, literal, para a tela não ter de inventá-la.
RAZAO_PISO_NAO_CALIBRADO = (
    "piso do drill NÃO CALIBRADO: 60 % aplicado a um drill mede a definição de "
    "drill. Medido no bloco da sessão 10 — 437 palavras da tutora contra 104 "
    "dele, 112 delas a mesma frase-moldura 16 vezes; as três mudanças de "
    "desenho propostas, juntas, dão 51,1 %, e chegar a 60 % exigiria ele falar "
    "3,8× mais. Enquanto não houver número, a quota sai SEM julgamento."
)

#: O dado que ninguém desenhou, e que a decisão 2 manda registrar sem concluir.
#: O melhor bloco já medido é o **aquecimento da sessão 11, com 36,2 %** —
#: contra 27,2 % do drill da mesma sessão. O bloco feito para ele falar perde
#: para o bloco que não foi feito para nada. **n=2 não é tendência**, e a
#: explicação não existe: a sessão 12 dá o terceiro ponto.
MELHOR_BLOCO_MEDIDO = (
    "aquecimento da sessão 11: 36,2 % — a melhor quota já medida, contra 27,2 % "
    "do drill da mesma sessão. O bloco de aquecimento não foi desenhado para "
    "elicitar nada. Isso NÃO está explicado, e n=2 não é tendência."
)

#: As palavras exatas que a UI tem de dizer. Não parafrasear.
VEREDITO_ABAIXO = "falha do bloco, não do aluno"

#: Abaixo disto a quota não descreve o bloco: descreve um turno.
#:
#: Medido nas sessões 6–9: o turno **mediano da tutora tem 40 palavras** (p90
#: 61, máximo 76) e o do Bruno tem **7** (p90 14). Um bloco de 30 palavras é
#: portanto menor que uma única fala dela — uma frase a mais ou a menos atravessa
#: o piso de 60 % sozinha.
#:
#: Quantos blocos cada candidato marca, nos 10 que existem hoje: **< 20 → 2**
#: (s1 com 0 e o `gespraech` da s9 com 6), **< 40 → 4** (mais s3 com 30 e s4 com
#: 22), **< 60 → 5** (mais s2 com 46). Os quatro primeiros já saem por
#: instrumentação incompleta, então na prática o limiar só decide sobre **um**
#: bloco real — e é justamente o que exibia "100 %" de 6 palavras.
N_MINIMO_PALAVRAS = 40


#: Fase 5, bloco 1.2. A fronteira do bloco é ALVO até que a tutora a anuncie e
#: `session/fronteira.py` ache o turno. Enquanto for alvo, a quota do bloco não
#: é apresentada como medida — ela sai `None` com este motivo.
#:
#: Medido na sessão 9: bloco `grammatik` declarado de 0 a 600 000 ms, drill de
#: fato de 1,3 s a 66,2 s. 534 s do bloco declarado são conversa livre, e é ela
#: que faz a janela declarada reportar 23,8 % onde o drill deu **13,1 %**.
MOTIVO_FRONTEIRA = "fronteira_nao_medida"

#: `livre` sintético (sessão sem `session_blocks`): a fronteira é a própria
#: sessão, que É medida. Só `alvo` invalida a quota de bloco.
FRONTEIRAS_MEDIDAS = ("marca", "sessao")


@dataclass(frozen=True)
class QuotaBloco:
    session_id: int
    kind: str
    category: str | None
    t_start_ms: int
    t_end_ms: int | None
    palavras_bruno: int
    palavras_tutora: int
    #: 'sessao' | 'marca' | 'alvo'. Ver `FRONTEIRAS_MEDIDAS`. O default é a
    #: fronteira medida porque `da_sessao()` agrega a sessão inteira, cujo
    #: recorte é `sessions.duration_s` — esse, sim, medido.
    fronteira: str = "sessao"

    @property
    def total(self) -> int:
        return self.palavras_bruno + self.palavras_tutora

    @property
    def fronteira_medida(self) -> bool:
        return self.fronteira in FRONTEIRAS_MEDIDAS

    @property
    def pct_janela_declarada(self) -> float | None:
        """A quota da JANELA que foi declarada, medida ou não. Existe para que
        o número cru não desapareça: guardar em vez de apagar é o mesmo desenho
        de `texto_nao_falado`. Na sessão 9 vale 23,8 % e mistura 534 s de
        conversa livre — por isso ele não se chama `pct`."""
        return (100.0 * self.palavras_bruno / self.total) if self.total else None

    @property
    def pct(self) -> float | None:
        """A quota do BLOCO. `None` em dois casos, e eles são diferentes:

        - ninguém falou — ausência de denominador, que não é 0 %;
        - a fronteira ainda é alvo — o recorte não mede o que o nome promete.

        `motivo_sem_pct` diz qual dos dois.
        """
        if not self.fronteira_medida:
            return None
        return self.pct_janela_declarada

    @property
    def motivo_sem_pct(self) -> str | None:
        if not self.fronteira_medida:
            return MOTIVO_FRONTEIRA
        return None if self.total else "sem_denominador"

    @property
    def piso(self) -> float | None:
        """O piso DESTE bloco. `None` = não calibrado (ver `PISO_POR_KIND`)."""
        return PISO_POR_KIND.get(self.kind, PISO_PCT)

    @property
    def piso_calibrado(self) -> bool:
        return self.piso is not None

    @property
    def aprovado(self) -> bool | None:
        """`None` também quando o piso não está calibrado — e aí o `None` não é
        ausência de dado, é ausência de critério. São coisas diferentes e
        `motivo_sem_veredito` as separa."""
        if self.pct is None or self.piso is None:
            return None
        return self.pct >= self.piso

    @property
    def motivo_sem_veredito(self) -> str | None:
        """Por que não há aprovação/reprovação, quando há número."""
        if self.pct is not None and self.piso is None:
            return "piso_nao_calibrado"
        return None

    @property
    def n_pequeno(self) -> bool:
        return 0 < self.total < N_MINIMO_PALAVRAS

    @property
    def veredito(self) -> str:
        if not self.fronteira_medida:
            # A ressalva é literal e diz o que pode estar dentro do bloco. Ela
            # NÃO é "não sabemos": o número da janela vai junto, nomeado.
            janela = self.pct_janela_declarada
            crua = f"{janela:.1f} %" if janela is not None else "sem denominador"
            return (f"quota de bloco NÃO MEDIDA ({MOTIVO_FRONTEIRA}): a "
                    f"fronteira é o alvo de desenho, não uma marca — o bloco "
                    f"declarado pode conter conversa livre, e na sessão 9 "
                    f"continha 534 s dela. A janela declarada dá {crua}, que "
                    f"não é a quota do bloco.")
        if self.pct is None:
            return "sem fala no bloco — sem denominador, não é 0 %"
        # A ressalva vem ANTES do número, e não depois: o `gespraech` da sessão
        # 9 mostra "100 %" de 6 palavras, e quem lê da esquerda para a direita
        # já formou a impressão quando chega ao rodapé.
        alerta = (f"n={self.total} palavras, menos que um turno mediano da "
                  f"tutora ({N_MINIMO_PALAVRAS}) — a quota descreve um turno, "
                  f"não o bloco. ") if self.n_pequeno else ""
        # Fase 6, decisão 2. O número sai; o julgamento, não. Dizer "abaixo do
        # piso" aqui seria reprovar o bloco por um critério que mede a definição
        # de drill — e dizer "acima" seria pior ainda.
        if self.piso is None:
            return (f"{alerta}{self.pct:.1f} % — SEM VEREDITO. "
                    f"{RAZAO_PISO_NAO_CALIBRADO}")
        if self.pct >= self.piso:
            return f"{alerta}{self.pct:.1f} % — acima do piso de {self.piso:.0f} %"
        return (f"{alerta}{self.pct:.1f} % — ABAIXO do piso de {self.piso:.0f} %: "
                f"{VEREDITO_ABAIXO}")


def por_bloco(con: sqlite3.Connection, session_id: int) -> list[QuotaBloco]:
    """Palavras por falante em cada bloco. Fonte única: `text_live`, nos dois.

    A conta mora na view `v_quota_fala` desde o bloco 9, e este módulo a LÊ.
    Antes era o contrário — a conta aqui, a legenda na view — e a UI, que só
    pode ler view (C-F4-1), teria de chamar este módulo, que lia tabela. Duas
    implementações da mesma soma divergiriam em silêncio no dia em que a regra
    de atribuição de turno mudasse num dos dois lados.

    As regras que valiam continuam valendo, agora escritas em SQL: sessão sem
    `session_blocks` vira um bloco único `livre` (é o que faz o controle do
    experimento sair pelo mesmo caminho que o tratamento), e turno sem
    `started_ms` cai no primeiro bloco.
    """
    return [
        QuotaBloco(
            session_id=session_id, kind=r["kind"], category=r["category"],
            t_start_ms=r["t_start_ms"], t_end_ms=r["t_end_ms"],
            palavras_bruno=r["palavras_bruno"],
            palavras_tutora=r["palavras_tutora"],
            fronteira=r["fronteira"])
        for r in con.execute(
            """SELECT kind, category, t_start_ms, t_end_ms, fronteira,
                      palavras_bruno, palavras_tutora
                 FROM v_quota_fala WHERE session_id = ? ORDER BY t_start_ms""",
            (session_id,))
    ]


def da_sessao(con: sqlite3.Connection, session_id: int) -> QuotaBloco:
    """A sessão inteira como um bloco só. É o que compara formato com formato."""
    partes = por_bloco(con, session_id)
    return QuotaBloco(
        session_id=session_id, kind="sessão", category=None,
        t_start_ms=0, t_end_ms=None,
        palavras_bruno=sum(p.palavras_bruno for p in partes),
        palavras_tutora=sum(p.palavras_tutora for p in partes))


def controle(con: sqlite3.Connection,
             *, ressalva_de_versao: bool = False) -> list[QuotaBloco]:
    """As sessões do formato livre com turnos de usuário — o grupo de controle.

    O filtro `>= 5` turnos não é arbitrário e não é sobre qualidade de fala: as
    sessões 1–4 têm **zero** turnos de usuário gravados e a 5 tem **3** para 92
    linhas da tutora. Incluí-las mediria a instrumentação incompleta daquele
    dia, não o formato. Desde o bloco 2 esse corte mora em `v_experimento`, que
    o aplica uma vez só para os dois braços.

    **C-F5-1:** se o controle abranger mais de uma versão de formato, isto
    levanta `VersoesMisturadas`. `ressalva_de_versao=True` agrega mesmo assim —
    e aí quem chamou tem de dizer isso na tela.
    """
    from tutor.session import experimento as X

    ss, _ = X.agregar(con, X.CONTROLE, ressalva=ressalva_de_versao)
    return [da_sessao(con, s.session_id) for s in ss]


def tratamento(con: sqlite3.Connection,
               *, ressalva_de_versao: bool = False) -> list[QuotaBloco]:
    """O outro braço. Hoje é **uma** sessão, a 9, e o número dela estava errado
    até o bloco 1 desta fase. Continua n=1 depois do conserto."""
    from tutor.session import experimento as X

    ss, _ = X.agregar(con, X.TRATAMENTO, ressalva=ressalva_de_versao)
    return [da_sessao(con, s.session_id) for s in ss]
