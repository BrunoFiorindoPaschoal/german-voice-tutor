-- Fase 5, F5.13 — a fila de escrita ganha uma chave de origem ESTÁVEL.
--
-- ===========================================================================
-- A dívida que esta migration paga, e a que ela NÃO paga
-- ===========================================================================
-- O §8.4 do fechamento parcial fechou assim: «a fila continua sem FK, e a
-- próxima reavaliação repete isso. O conserto real é `origin_kind` +
-- `origin_id` virarem uma chave de conteúdo estável, e ele não foi feito
-- nesta sessão.» É este arquivo.
--
-- `origin_id` aponta para `error_events.id` ou `lexical_gaps.id` sem foreign
-- key — de propósito, porque a coluna é polimórfica e o SQLite não sabe
-- expressar isso. `_limpar_derivados` apaga por sessão e reinsere com ids
-- novos, e a fila fica apontando para o vazio sem que nada reclame: 16 de 16
-- linhas em 2026-08-08.
--
-- `origin_key` é o mesmo remédio que o F5.12 aplicou a `bruno_facts`: uma
-- CHAVE NATURAL que sobrevive à troca de id. Lá foi
-- `(session_id, segment_idx, config_label)`; aqui é o conteúdo do erro.
--
-- ===========================================================================
-- Por que NÃO reaproveitar `content_hash`
-- ===========================================================================
-- Ele existe, é estável, e seria de graça. E estaria errado: `content_hash` é
-- hash do CARD (`front`/`back` renderizados), não da origem. O F3.10 inverteu
-- frente e verso de todas as linhas e o F3.11 deu um `--regenerar` que reescreve
-- o texto sob demanda — as duas coisas mudam `content_hash` sem que a origem
-- tenha mudado nada. Uma chave que se move quando o formato do card muda não é
-- chave de origem; é coincidência com data de validade.
--
-- `origin_key` é calculada sobre os CAMPOS da origem
-- (`tutor.anki.queue.chave_de_origem`), e por isso atravessa mudança de
-- formato de card.
--
-- ===========================================================================
-- O que ela recupera das 16 órfãs: ZERO, e isso está MEDIDO
-- ===========================================================================
-- Medido em 2026-08-08 antes de escrever uma linha desta migration: das 16
-- linhas órfãs, **nenhuma** casa por conteúdo com nenhum dos 20 candidatos
-- atuais. A reavaliação retroativa não renumerou os mesmos vereditos — ela
-- produziu vereditos DIFERENTES (o contrato do F5.8 passou a exigir o núcleo
-- no `evidence_de`, e `error_events` foi de 29 para 33 com trechos outros).
--
-- A melhor semelhança de todas é a fila#9, a proveniência da note escrita:
-- `Suche eine Werkstudentstelle` contra `in der Suche eine Werkstättestelle`,
-- 0,77 de razão. **Não foi religada, e não religar é a decisão.** Casar a 0,77
-- seria a âncora chutada que o §8.3 recusou nos fatos, com o agravante de que
-- aqui ela sustentaria o «por quê» de uma note que está na coleção.
--
-- Então esta migration:
--   * NÃO desfaz a perda de 2026-08-08. Nada desfaz;
--   * dá às 16 uma chave retroativa (a do snapshot pré-reavaliação), para que
--     a perda deixe de ser «origin_id 33, que não existe» e passe a ser «este
--     erro, com este texto, que o veredito atual já não contém»;
--   * impede que a PRÓXIMA reavaliação repita a perda quando o veredito for o
--     mesmo — que é o caso normal, e não foi o de 2026-08-08.

PRAGMA foreign_keys = ON;

ALTER TABLE anki_write_queue ADD COLUMN origin_key TEXT;

-- Parcial porque as linhas pré-F5.13 nascem NULL e o backfill delas depende de
-- um arquivo de baseline, não desta migration. NULL não colide com NULL no
-- SQLite, então o índice não atrapalha a transição.
CREATE UNIQUE INDEX IF NOT EXISTS ix_queue_origin_key
    ON anki_write_queue (origin_kind, origin_key)
    WHERE origin_key IS NOT NULL;

-- Índice de leitura para o religamento, que varre por chave.
CREATE INDEX IF NOT EXISTS ix_queue_origin_key_lookup
    ON anki_write_queue (origin_key);
