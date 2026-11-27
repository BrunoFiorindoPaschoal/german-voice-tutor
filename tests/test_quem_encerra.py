"""Bloco 25 — quem encerra a sessão, e a memória que voltou a crescer.

A sessão 15 durou **706 s** e o `ended_by` dela é `end_session`: o modelo
encerrou, no meio de uma conversa que estava boa, logo depois de cruzar o piso
de `exit_min_duration_s = 600`. A sessão 12 tem os mesmos 706 s pelo mesmo
motivo. Cada teste aqui trava uma peça do conserto.
"""

from __future__ import annotations

import inspect
import pathlib
import re

import pytest

from tutor.planner import prompt as P
from tutor.session import canal as C
from tutor.session import runner as SR
from tutor.state import db
from tutor.voice import ferramentas as FERR
from tutor.voice import live_backend as LB

MIGR = pathlib.Path(__file__).resolve().parent.parent / "migrations"


def sem_comentario(fonte: str) -> str:
    """Tira docstrings e `#` do fonte antes de procurar comportamento nele.

    Não é rigor decorativo: os comentários deste bloco CITAM o comportamento
    velho de propósito — «a frase “beendest du das Gespräch” era o timer» — e
    um teste que procurasse a string crua acusaria a explicação do conserto
    como se fosse o defeito. Foi o que aconteceu na primeira rodada destes
    testes, e a lição é a mesma do F5.29: casar por texto exige qualificar
    onde o texto está.
    """
    sem_doc = re.sub(r'("""|\'\'\')(?:.|\n)*?\1', "", fonte)
    return "\n".join(
        l for l in sem_doc.splitlines() if not l.lstrip().startswith("#"))


@pytest.fixture()
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.migrate(c, MIGR)
    return c


# ======================================================= A tutora não encerra

def test_a_ferramenta_end_session_NAO_EXISTE_MAIS():
    """O nome sumiu do registro de ferramentas, e o novo não seta `encerrada`.

    Ler o código-fonte é o único jeito daqui: registrar a ferramenta acontece
    dentro de `montar()`, e exercê-la de verdade exigiria um pipeline de voz
    inteiro. É o mesmo recurso que `test_reafirmar_tem_chamador` usa, e pela
    mesma razão.

    A declaração mudou de casa: saiu de dentro de `live_backend.converse` e foi
    para `voice/ferramentas.py`, porque com o backend de texto (sandbox) passou
    a haver DOIS caminhos de conversa e duas cópias divergiriam em silêncio.
    A invariante não mudou — só o endereço.
    """
    fonte = sem_comentario(inspect.getsource(FERR))
    assert 'name="end_session"' not in fonte, (
        "a ferramenta que encerrava a sessão voltou")
    assert 'name="objectives_met"' in fonte

    # E o handler dela não pode pedir o fim. Esta é a asserção que importa: o
    # nome podia ter mudado sem o comportamento mudar junto.
    handler = fonte[fonte.index("async def _objectives_met"):
                    fonte.index("return ToolsSchema")]
    assert "encerrada.set()" not in handler, (
        "`objectives_met` está encerrando a sessão — ela só relata")
    assert 'estado["ended_by"] = "end_session"' not in fonte
    assert "session_continues" in handler, (
        "o modelo precisa saber que a chamada NÃO encerrou nada, senão ele "
        "espera um fim que não vem e para de conduzir a conversa")


def test_NENHUM_backend_declara_a_ferramenta_por_conta_propria():
    """A razão de `voice/ferramentas.py` existir, travada como teste.

    Com dois caminhos de conversa — a voz do Bruno e o texto do sandbox —, uma
    segunda declaração de `objectives_met` cumpriria o contrato no dia em que
    fosse escrita e pararia de cumprir na primeira vez que uma das duas mudasse.
    A divergência seria **silenciosa e do pior tipo**: o sandbox continuaria
    achando defeitos, e os defeitos deixariam de valer para as sessões dele —
    sem sintoma nenhum, porque nada quebra quando duas strings alemãs discordam.

    Mesmo argumento de `MARCA_DE` viver num módulo só e o prompt importá-la.
    """
    import importlib

    for nome in ("tutor.voice.live_backend", "tutor.voice.texto_backend"):
        try:
            mod = importlib.import_module(nome)
        except ModuleNotFoundError:
            continue          # o backend de texto ainda pode não existir
        fonte = sem_comentario(inspect.getsource(mod))
        assert 'name="objectives_met"' not in fonte, (
            f"{nome} declara `objectives_met` por conta própria em vez de "
            f"importar de `voice/ferramentas.py`. Duas declarações divergem, "
            f"e a divergência não levanta erro nenhum.")
        assert "ferramentas.montar(" in fonte, (
            f"{nome} não monta as ferramentas pelo módulo único")


def test_o_prompt_manda_CONTINUAR_e_nao_encerrar():
    """O texto que a sessão 15 obedeceu ao pé da letra, invertido.

    A asserção é sobre a STRING MONTADA, não sobre o fonte: é ela que chega ao
    modelo, e é nela que a sessão 15 leu que devia encerrar.
    """
    texto = P._abbruch_de(True)
    assert "beendest du das Gespräch" not in texto
    assert "25 Minuten" not in texto, (
        "o teto de 25 min era o escape de uma ferramenta que não existe mais")
    assert "objectives_met" in texto
    # A proibição tem de estar explícita, e não só implícita na ausência.
    assert "beendest die Stunde NIE" in texto


def test_o_canal_tem_o_tipo_objetivos():
    assert "objetivos" in C.TIPOS


def test_uma_sessao_v9_continua_com_linha_propria(con):
    """Ponta a ponta contra o banco migrado: o gatilho deixa a sessão entrar."""
    linha = con.execute(
        "SELECT mudou FROM formato_versoes WHERE formato='dois_blocos' "
        "AND versao=9").fetchone()
    assert linha is not None, "o bump não tem linha e o gatilho vai recusar"
    assert len(linha["mudou"]) > 200, "a linha tem de dizer o que mudou"

    con.execute(
        """INSERT INTO sessions (started_at, duration_s, agenda, status,
                                 formato, formato_versao)
           VALUES ('2026-09-08T10:00:00', 900, '{}', 'completed',
                   'dois_blocos', 7)""")
    con.commit()


def test_v5_continua_com_linha_propria_e_comparavel_a_si_mesma(con):
    """O bump 5->6 não reescreve a história: a sessão 21 fica v5."""
    linha = con.execute(
        "SELECT mudou FROM formato_versoes WHERE formato='dois_blocos' "
        "AND versao=5").fetchone()
    assert linha is not None


def test_o_runner_separa_INTERRUPT_de_erro():
    """A1 tirou o poder de encerrar do modelo; `interrupt` virou o único fim.

    Enquanto `end_session` existia, o sinal era o caminho raro. Agora ele é o
    caminho de todo dia, e a janela em que ele caía no `except BaseException`
    genérico — marcando a sessão `aborted` com o motivo «KeyboardInterrupt: »,
    indistinguível de um crash — deixou de ser canto escuro.
    """
    fonte = inspect.getsource(SR.run_session)
    i_ki = fonte.index("except KeyboardInterrupt")
    i_be = fonte.index("except BaseException")
    assert i_ki < i_be, (
        "o `except KeyboardInterrupt` tem de vir ANTES do genérico, senão "
        "ele nunca é alcançado")
    assert "interrompida pelo Bruno" in fonte


def test_a_gravacao_do_record_e_BLINDADA_contra_o_sinal():
    """O pior caso: a sessão existe em memória e some por um clique a mais.

    Encerrar pela GUI manda `CTRL_BREAK_EVENT`; o pipeline fecha e o `converse`
    devolve o record. Um segundo clique — ou o dedo insistindo no Ctrl+C, que é
    o reflexo de quem acha que não funcionou — cairia exatamente no intervalo
    entre receber o record e gravá-lo.
    """
    fonte = sem_comentario(inspect.getsource(SR.run_session))
    i = fonte.index("_adiado")
    trecho = fonte[i:fonte.index("if topico_gramatica", i)]
    assert "save_turns_and_segments" in trecho
    assert "except KeyboardInterrupt" in trecho
    # Limitada: um laço infinito trocaria «perde a sessão» por «trava sem
    # sair», e travado não tem nem a mensagem.
    assert "range(3)" in trecho
    # E o sinal não é engolido: ele sai no evento `fim`.
    assert "sinal_adiado" in fonte


# =========================================== Os dois campos mortos do perfil

def test_o_prompt_LE_a_lingua_materna_e_o_objetivo(con):
    """F6.10, pago no bump. A prosa hardcoded tinha de sumir junto."""
    from tutor.state import profile

    profile.definir(con, "lingua_materna", "Klingonisch")
    profile.definir(con, "objetivo_nivel", "Niveau C1, Ziel C2")
    texto = P._perfil_de(con)
    assert "Klingonisch" in texto
    assert "Niveau C1, Ziel C2" in texto
    assert "Portugiesisch (Brasilien). Niveau B2" not in texto


def test_perfil_SEM_as_chaves_ainda_monta_frase_inteira(con):
    """Perfil vazio não pode produzir alemão truncado no 1º parágrafo."""
    texto = P._perfil_de(con)
    assert "Muttersprache Portugiesisch (Brasilien)." in texto
    assert "Niveau B2, Ziel C1." in texto


# ================================================== O aviso na tela da GUI

def test_a_tela_desenha_o_aviso_e_diz_que_e_DICA():
    """Regra do F6.18: dica de tela, nunca autoridade. O aviso diz que é a
    TUTORA achando, e que a aula continua — quem encerra é o aluno."""
    from tutor.ui import app

    js = app.JS_AULA
    assert "e.tipo === 'objetivos'" in js
    assert "Your tutor thinks" in js
    assert "end the lesson whenever you like" in js


def _pagina_com_aula(con):
    from tutor.ui import app, servidor

    class _ProcVivo:
        pid = 1

        def poll(self):
            return None

    antes = servidor._PROCESSO["popen"]
    servidor._PROCESSO["popen"] = _ProcVivo()
    try:
        return app.pagina_aula(con, False, None)
    finally:
        servidor._PROCESSO["popen"] = antes


def test_o_aviso_e_ALERT_e_nao_status(con):
    """`role="status"` é *polite*: ele espera o leitor de tela terminar.

    Este aviso chega no meio de uma conversa em alemão, que é exatamente
    quando ninguém está olhando a tela.
    """
    html = _pagina_com_aula(con)
    aviso = html.split('id="aviso-objetivos"')[1][:120]
    assert 'role="alert"' in aviso and 'aria-live="assertive"' in aviso


def test_o_BOTAO_de_encerrar_ESTA_NA_PAGINA(con):
    """O achado do bloco 25: `encerrar` era montado e nunca entrava no HTML.

    Agora que a tutora não encerra mais, este botão é o **único** jeito de
    acabar uma aula pela GUI. Este teste é a razão de o próximo não sumir.
    """
    from tutor.ui import app, servidor

    com = _pagina_com_aula(con)
    assert '<button id="btn-encerrar"' in com
    assert 'id="encerrar-estado"' in com, (
        "sem o parágrafo de estado, o clique fica sem resposta visível")

    # Sem aula, a página é o lançador — e diz que não há aula, não some muda.
    servidor._PROCESSO["popen"] = None
    sem = app.pagina_aula(con, False, None)
    assert '<button id="btn-encerrar"' not in sem
    assert "No lesson in progress" in sem


def test_o_bip_e_GERADO_e_nao_um_arquivo():
    """Não há rota de estático. E ele não pode levantar quando o navegador
    recusa o autoplay: o aviso visual é o que importa, o som é reforço."""
    from tutor.ui import app

    js = app.JS_AULA
    assert "createOscillator" in js
    assert "<audio" not in js and ".mp3" not in js and ".wav" not in js
    bipar = js[js.index("function bipar()"):js.index("function zerarContagens")]
    assert "catch" in bipar


def test_o_aviso_ZERA_quando_o_fluxo_reabre():
    """F6.24: uma passada é uma passada."""
    from tutor.ui import app

    js = app.JS_AULA
    zerar = js[js.index("function zerarContagens"):js.index("function esc")]
    assert "objetivosVistos = false" in zerar
    assert "alvo.hidden = true" in zerar


def test_o_aviso_e_IDEMPOTENTE():
    """O modelo insistir não é erro, e não é motivo para a tela apitar de novo.

    Mora em `voice/ferramentas.py` desde a extração — e por morar lá, vale para
    os DOIS backends de uma vez, que é o ponto da extração.
    """
    fonte = inspect.getsource(FERR)
    assert 'estado["objetivos_relatados"]' in fonte
    assert re.search(r'if not estado\["objetivos_relatados"\]', fonte)


# ============================================================ o backfill existe

