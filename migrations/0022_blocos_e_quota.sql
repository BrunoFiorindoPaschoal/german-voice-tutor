-- Fase 4, bloco 6 — o formato de duas partes, como EXPERIMENTO com controle.
--
-- ---------------------------------------------------------------------------
-- O controle não precisa ser esperado: ele já está no banco
-- ---------------------------------------------------------------------------
-- O enunciado pede que a instrumentação de palavras por bloco rode também no
-- formato atual. Ela roda — retroativamente, sem uma sessão nova. Medido em
-- 2026-08-07 sobre `session_turns.text_live`:
--
--   sessão 5: Bruno  37 · tutora 126 →  22,7 %
--   sessão 6: Bruno 264 · tutora 523 →  33,5 %
--   sessão 7: Bruno 111 · tutora 376 →  22,8 %
--   sessão 8: Bruno 189 · tutora 467 →  28,8 %
--
-- **O piso de 60 % reprova as quatro.** A pior fica a 1/3 do piso, a melhor a
-- pouco mais da metade. Isso não é um resultado sobre o Bruno: é o formato
-- livre, com a tutora fazendo pergunta longa e comentando a resposta, gastando
-- ~70 % das palavras da aula. É por isso que o piso está escrito como está.
--
-- Sessões 1–4 não são computáveis: **zero turnos de usuário gravados**. A
-- sessão 5 tem 3 turnos para 92 linhas da tutora, então o 22,7 % dela é frágil.
-- O controle honesto é n = 3 (sessões 6, 7 e 8).
--
-- ---------------------------------------------------------------------------
-- A escolha de fonte, e o quanto ela muda o número
-- ---------------------------------------------------------------------------
-- Há duas contagens possíveis das palavras do Bruno, e elas divergem:
--
--   sessão 6: live 264 · verbatim do avaliador 391 → razão 1,48
--   sessão 7: live 111 · verbatim 113 → 1,02
--   sessão 8: live 189 · verbatim 178 → 0,94
--
-- A divergência de 48 % está na sessão 6 — a mesma cujo verbatim declara
-- segmentos a 17,8 e 26,1 pal/s, ou seja, a que tem alucinação medida. O
-- verbatim ali **superconta**, e usá-lo inflaria a cota do Bruno com palavras
-- que ele não disse.
--
-- A quota usa `session_turns.text_live` para os DOIS falantes: fonte única,
-- comparação simétrica. E o resultado é robusto à escolha — mesmo tomando o
-- verbatim para a sessão 6, a cota vai a 42,8 %, ainda longe dos 60 %.
--
-- Como `text_live` do usuário pode subcontar (barge-in trunca), a cota medida
-- é **piso do piso**. Está dito na legenda da view, que é onde a UI lê.

PRAGMA foreign_keys = ON;

-- Qual formato a sessão usou. O default é o das oito sessões existentes, para
-- que o backfill seja a verdade e não uma suposição.
ALTER TABLE sessions ADD COLUMN formato TEXT NOT NULL DEFAULT 'livre'
    CHECK (formato IN ('livre', 'dois_blocos'));

-- ------------------------------------------------------------ session_blocks
-- As partes de uma sessão, com fronteira em ms. Sessão no formato `livre` não
-- tem linha aqui, e isso é proposital: a quota trata "sem bloco" como um bloco
-- único do tipo `livre`, e é assim que o controle sai de graça.
CREATE TABLE session_blocks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  INTEGER NOT NULL REFERENCES sessions(id),
    kind        TEXT    NOT NULL CHECK (kind IN ('gruss', 'grammatik', 'gespraech')),
    t_start_ms  INTEGER NOT NULL CHECK (t_start_ms >= 0),
    t_end_ms    INTEGER CHECK (t_end_ms IS NULL OR t_end_ms >= t_start_ms),
    -- O tópico, quando o bloco for de gramática. Amarra o eixo do bloco 5 à
    -- medida do bloco 6: sem isto, "o bloco de gramática falhou" não diz qual.
    category    TEXT REFERENCES grammar_topics(category),
    created_at  TEXT    NOT NULL,
    UNIQUE (session_id, kind, t_start_ms),
    CHECK (kind <> 'grammatik' OR category IS NOT NULL)
);
CREATE INDEX idx_sblocks_sess ON session_blocks(session_id, t_start_ms);

-- Sessão marcada `livre` não pode ter bloco, e sessão `dois_blocos` sem bloco
-- nenhum é um experimento que se declara e não acontece — o pior dos dois
-- mundos, porque o número sairia igual ao do controle e pareceria resultado.
CREATE TRIGGER trg_bloco_exige_formato
BEFORE INSERT ON session_blocks
WHEN (SELECT formato FROM sessions WHERE id = NEW.session_id) <> 'dois_blocos'
BEGIN
    SELECT RAISE(ABORT, 'sessao marcada livre nao pode ter session_blocks — o controle do experimento e justamente a sessao sem blocos, e misturar os dois faria o numero do controle virar o numero do tratamento sem ninguem ver');
END;

-- ---------------------------------------------------------------- v_quota_fala
-- C-F4-2: denominador, monotonicidade e legenda em coluna. A legenda carrega
-- **as palavras exatas** que o enunciado exigiu — "falha do bloco, não do
-- aluno" — porque a UI do bloco 9 lê a legenda, não este comentário.
CREATE VIEW v_quota_fala AS
SELECT
    60   AS piso_pct,
    0    AS monotonico,
    'Quota de fala do Bruno = palavras dele / palavras totais do bloco. Denominador = palavras do bloco (dele + da tutora), nunca o tempo. Abaixo de 60 % é FALHA DO BLOCO, NÃO DO ALUNO: o bloco foi desenhado para que ele fale, e se ele não falou é o desenho que não elicitou. Contado sobre session_turns.text_live nos dois falantes; o lado do usuário pode subcontar quando há barge-in, então a quota medida é piso do piso. Controle do formato livre (sessões 6-8): 33,5 %, 22,8 %, 28,8 % — as três reprovam.' AS legenda;
