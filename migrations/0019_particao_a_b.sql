-- Fase 4, bloco 3 — partição dura A (produção) × B (compreensão).
--
-- O que muda de verdade: até aqui a agenda era UMA lista, e o prompt dizia
-- "Nenne sie nicht zuerst" sobre a lista inteira. A partir daqui há dois
-- conjuntos com instruções OPOSTAS para a tutora:
--
--   A · `cohort`, `due`, `dead_vocab` — produção. A tutora NUNCA diz o lema.
--       Só estes podem gerar `produced` e só estes vão ao avaliador.
--   B · `leech` — compreensão. A tutora DEVE usar o lema, de forma que
--       entendê-lo seja necessário para a conversa seguir.
--
-- Instruções opostas na mesma lista é uma fábrica de eco: foi exatamente assim
-- que `Tätigkeit` saiu da boca da tutora no turno 0 da sessão 6, aos 12,6 s, e
-- voltou registrada como produção do Bruno. C-F4-5 é o que torna B seguro, e
-- ele mora AQUI, no banco, não numa convenção do Python — o `modo` decide o
-- que a tutora pode dizer, e um invariante que só vive em Python é um
-- invariante que a próxima refatoração revoga sem perceber (mesmo argumento da
-- 0004 para I-1/I-2/I-3).
--
-- ---------------------------------------------------------------------------
-- Custo aceito de olhos abertos (§3, bloco 3): praticar leech falado NÃO mexe
-- no FSRS. O card continua vindo como leech no Anki. Isso é a tese (d) — o
-- Anki é dono do reconhecimento —, não é bug. Nada aqui escreve no Anki.
-- ---------------------------------------------------------------------------

PRAGMA foreign_keys = ON;

-- ------------------------------------------------------------------- modo
-- Default `produktion` porque é o caso seguro: um alvo cujo modo ninguém
-- declarou é um alvo cujo lema a tutora não pode dizer.
ALTER TABLE session_targets ADD COLUMN modo TEXT NOT NULL DEFAULT 'produktion'
    CHECK (modo IN ('produktion', 'verstehen'));

-- Backfill das oito sessões que já existem, com UMA exceção declarada.
--
-- Rotular `leech` → `verstehen` retroativamente é o certo: era o que aquelas
-- pautas queriam dizer. Mas a sessão 7 tem UM leech com `produced` já
-- registrado (`aufregen`, note 1720913036755). C-15 é append-only: aquele
-- fato não é revisável por uma decisão de design tomada depois. Se a linha
-- virasse `verstehen`, o gatilho abaixo passaria a ABORTAR qualquer
-- reavaliação da sessão 7 — o dado histórico derrubaria o código.
--
-- Então a exceção é explícita e é auditável por consulta: alvo de `leech` que
-- JÁ produziu continua `produktion`, e é visível com
--     SELECT * FROM session_targets WHERE source_list='leech' AND modo='produktion';
-- Hoje isso devolve exatamente uma linha. Não deve devolver duas.
UPDATE session_targets
   SET modo = 'verstehen'
 WHERE source_list = 'leech'
   AND NOT EXISTS (SELECT 1 FROM production_events e
                    WHERE e.session_id = session_targets.session_id
                      AND e.note_id    = session_targets.note_id
                      AND e.event_type = 'produced');

-- -------------------------------------------------------------- lemma_key
-- A interseção A ∩ B tem de ser vazia por LEMA, não por `note_id`. Medido no
-- deck real em 2026-08-06: a coorte elegível tem 1 678 linhas para 1 640 lemas
-- distintos (38 repetidos DENTRO dela), o pool de leech tem 1 499 para 1 490,
-- e três lemas estão nos dois conjuntos — `aufhören`, `gerade`, `Nachmittag`.
-- Deduplicar por `note_id`, que é o que o planner fazia, deixaria passar os
-- três: dois `note_id` diferentes, o mesmo lema, um em cada conjunto, e a
-- tutora autorizada a dizer em voz alta a palavra que ela devia elicitar.
--
-- Fica NULL para as oito sessões antigas, de propósito. A chave é calculada em
-- Python (`particao.chave`, com `casefold()`), e o `lower()` do SQLite é
-- ASCII-only: `Ä` não vira `ä`. Preencher aqui produziria chaves que NÃO
-- casam com as que o Python vai gerar — um índice que parece proteger e deixa
-- passar exatamente o caso alemão. O índice é parcial por causa disso, e a
-- partição começa a valer nas sessões novas.
ALTER TABLE session_targets ADD COLUMN lemma_key TEXT;

CREATE UNIQUE INDEX idx_targets_lemma_unico
    ON session_targets (session_id, lemma_key)
 WHERE lemma_key IS NOT NULL;

-- ------------------------------------------------------ C-F4-5, no banco
-- Lema do conjunto B não pode gerar `produced`. Ponto.
--
-- É BEFORE INSERT e é `RAISE(ABORT)`, não um filtro silencioso: se algum
-- caminho futuro tentar creditar produção a um alvo de compreensão, o certo é
-- a escrita explodir com o nome do invariante na mensagem. Contar como
-- produção uma palavra que a tutora acabou de dizer é a falha que este bloco
-- inteiro existe para impedir, e ela seria invisível — apareceria como
-- progresso.
CREATE TRIGGER trg_verstehen_nunca_produz
BEFORE INSERT ON production_events
WHEN NEW.event_type = 'produced'
 AND EXISTS (SELECT 1 FROM session_targets t
              WHERE t.session_id = NEW.session_id
                AND t.note_id    = NEW.note_id
                AND t.modo       = 'verstehen')
BEGIN
    -- Uma string só: SQLite não concatena literais adjacentes como C faz.
    SELECT RAISE(ABORT, 'C-F4-5: alvo do conjunto B (verstehen) nao gera produced — a tutora diz o lema por desenho, entao produzi-lo seria eco contado como vitoria');
END;
