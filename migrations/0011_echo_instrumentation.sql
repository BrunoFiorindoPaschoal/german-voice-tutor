-- Fase 2, F2.13.c/d. A tutora disse o lema antes do Bruno?
--
-- O I-1 ancora `evidence_de` no verbatim: prova que a palavra saiu da BOCA
-- dele. Não prova que saiu da CABEÇA dele. Se a tutora usou o lema na própria
-- pergunta, o que ficou registrado como produção é eco — e a métrica-mestre
-- conta eco como vitória, em silêncio.
--
-- Medido na sessão 6: 2 dos 7 alvos produzidos. `Tätigkeit` foi dito pela
-- tutora no TURNO 0, aos 12,6 s, porque `_einstieg_de()` injetava os três
-- primeiros lemas da coorte na instrução de abertura. O F2.13.a removeu a
-- lista de lá; se isso resolve, só duas sessões novas dizem.
--
-- === O que estas colunas NÃO fazem ========================================
-- Não bloqueiam nada, não invalidam nada, não alteram `vivos` e não entram em
-- `cohort_status`. São instrumentação: o entregável que sobrevive ao conserto.
-- Se o F2.13.a funcionar, elas passam a marcar zero e continuam úteis como
-- prova de que continua zero.
--
-- O NÚMERO É PISO. O casamento é por token exato mais prefixo de 5 caracteres;
-- o alemão flexiona, então o erro possível é falso negativo (`abschlachten` /
-- `schlachtete` não casa). Falso negativo SUBESTIMA a contaminação, que é a
-- direção conservadora — mas ninguém pode citar este número como exato.

PRAGMA foreign_keys = ON;

-- A tutora pronunciou o lema em ALGUM momento da sessão? Vale para a linha
-- `produced` E para a `targeted` (F2.13.d): um lema que a tutora usa de rotina
-- contamina a PRÓXIMA sessão, e sem registrar isso agora não haveria como
-- detectar depois. NULL = não medido (linhas anteriores à 0011).
ALTER TABLE production_events ADD COLUMN tutor_said_lemma INTEGER
    CHECK (tutor_said_lemma IS NULL OR tutor_said_lemma IN (0, 1));

-- Índice do turno da PRIMEIRA menção da tutora. NULL = nunca disse.
ALTER TABLE production_events ADD COLUMN tutor_turn_idx INTEGER;

-- Quanto ANTES da produção do Bruno a tutora disse, em ms. NULL = não houve
-- produção, ou a tutora só disse DEPOIS. Positivo = eco.
ALTER TABLE production_events ADD COLUMN tutor_lead_ms INTEGER;
