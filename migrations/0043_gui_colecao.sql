-- Fase 6, bloco 7. A GUI lê view, e o que ela precisa mostrar ainda não tinha.
--
-- === Por que uma view para uma coisa que o CLI já imprime ==================
-- `tutor status` lê `sync_runs` e `anki_notes` direto, e continua lendo: são
-- CLIs da Fase 0 e reescrevê-los quebraria código entregue. O que NÃO acontece
-- é a camada nova herdar o hábito — C-F4-1 vale para `tutor/ui/`, e o teste que
-- o cobra varre `tutor/ui/*.py` por AST, inclusive o módulo do servidor que
-- nasce hoje.
--
-- Sem esta view, a única saída para a GUI mostrar «6 932 notes» seria chamar
-- `queries.deck_summary()`, que faz o SELECT em outro pacote. O AST não veria
-- SQL nenhum em `tutor/ui/` e o teste passaria — verde por indireção, que é a
-- forma preguiçosa deste projeto falhar em silêncio pela décima terceira vez.
-- A regra é sobre onde o denominador mora, não sobre onde a string está.
--
-- === O que ela NÃO é ======================================================
-- Não é métrica e não entra em `metric_axes`. A contagem de notes é um FATO
-- OPERACIONAL — quantas notes o espelho tinha no último sync —, não um eixo:
-- ela não tem denominador congelado, não é monotônica, e anda quando o Bruno
-- acrescenta card à mão (28 vieram assim entre 03-08 e 08-08). Registrá-la
-- como eixo daria a ela uma legenda de eixo, e legenda errada é pior que
-- legenda ausente.
--
-- Ela existe para uma coisa só: a tela poder dizer «a coleção está intocada»
-- com o número ao lado, que é o critério 2 do §9 desta rodada e o único item
-- da lista cujo dano é dano de verdade.

PRAGMA foreign_keys = ON;

CREATE VIEW v_colecao AS
SELECT
    (SELECT finished_at FROM sync_runs
      WHERE finished_at IS NOT NULL ORDER BY id DESC LIMIT 1) AS ultimo_sync,
    (SELECT notes_upserted FROM sync_runs
      WHERE finished_at IS NOT NULL ORDER BY id DESC LIMIT 1) AS notes,
    (SELECT fsrs_active FROM sync_runs
      WHERE finished_at IS NOT NULL ORDER BY id DESC LIMIT 1) AS fsrs_ativo,
    (SELECT count(*) FROM anki_notes)                          AS notes_no_espelho,
    -- A única note que o tutor escreveu tem esta tag. O contador de «zero
    -- notes escritas» acabou em 2026-08-06 17:44, e o que substitui um
    -- contador zerado não é outro contador zerado: é o número de verdade.
    (SELECT count(*) FROM anki_notes WHERE tags LIKE '%tutor::%')
                                                               AS notes_do_tutor;
