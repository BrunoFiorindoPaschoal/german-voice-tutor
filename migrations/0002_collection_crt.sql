-- `due` do Anki é contado em dias desde a criação da coleção (`col.crt`).
-- Guardando o crt no espelho, as consultas de leitura deixam de precisar abrir
-- a coleção — ou seja, funcionam com o Anki aberto, que é o caso normal de uso.
ALTER TABLE sync_runs ADD COLUMN collection_crt INTEGER;
