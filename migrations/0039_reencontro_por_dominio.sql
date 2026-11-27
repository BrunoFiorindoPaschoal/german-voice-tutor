-- F5.22 — contar as vezes em que o casamento estreito PODIA ter disparado.
--
-- Separado do 0038 por um motivo prosaico e que vale registrar: o 0038 já tinha
-- sido aplicado ao banco do Bruno quando esta view foi escrita, e migration
-- aplicada não roda de novo. Editar o arquivo aplicado deixaria o banco dele
-- diferente do de qualquer clone novo — divergência silenciosa de schema, que é
-- o tipo de coisa que só aparece três semanas depois.

-- F5.17 ligou a promoção com casamento de `fact_key` EXATA, e declarou que isso
-- é estreito: o fato 7 diz `Werkstudentenstelle`, o Bruno reafirmou com
-- `Praktikum`, chave diferente, fato novo, nada promovido. A sessão 10
-- confirmou a previsão — 2 fatos gravados, 0 reencontrados, 0 promovidos.
--
-- Alargar o casamento é casar paráfrase, que é heurística de língua e não entra
-- sem taxa de erro medida (C-9). Mas «se ele nunca dispara isso é dado» só é
-- verdade se alguém contar as vezes em que ele PODIA ter disparado. Esta view é
-- esse contador.
--
-- O que ela conta é mecânico e não julga alemão: **fato novo num domínio que já
-- tinha fato de sessão anterior.** É a população dentro da qual uma paráfrase
-- se esconderia — não é a paráfrase, e a diferença está na legenda. Um número
-- alto aqui, sessão após sessão, é o argumento para reabrir C-9 com dado; um
-- número baixo diz que o estreito não está custando nada.
CREATE VIEW v_reencontro_por_dominio AS
SELECT novo.first_session_id AS session_id,
       novo.dominio,
       count(*) AS n_fatos_novos,
       (SELECT count(*) FROM bruno_facts v
         WHERE v.dominio = novo.dominio
           AND v.first_session_id < novo.first_session_id) AS n_ja_existiam,
       'fatos novos no domínio' AS denominador,
       0 AS monotonico,
       'CANDIDATOS a reencontro por paráfrase, não reencontros. Conta fato novo em domínio que já tinha fato de sessão anterior — a população onde uma paráfrase se esconderia. Dizer que É paráfrase exige ler alemão, e por isso o número só serve para decidir se vale reabrir o C-9, nunca para promover nada.' AS legenda
  FROM bruno_facts novo
 WHERE EXISTS (SELECT 1 FROM bruno_facts v
                WHERE v.dominio = novo.dominio
                  AND v.first_session_id < novo.first_session_id)
 GROUP BY novo.first_session_id, novo.dominio;

-- View é eixo, e eixo sem declaração não entra (`tests/test_eixos.py`). A
-- auditoria pegou esta na primeira rodada, que é o que ela existe para fazer.
INSERT INTO metric_axes (axis, view_name, denominador, denominador_congelado,
                         monotonico, legenda_obrigatoria, legenda, fonte)
VALUES ('reencontro_por_dominio', 'v_reencontro_por_dominio',
        'fatos novos no domínio, por sessão', 0, 0, 1,
        'CANDIDATOS a reencontro por paráfrase, não reencontros. Conta fato novo em domínio que já tinha fato de sessão anterior — a população onde uma paráfrase se esconderia. Dizer que É paráfrase exige ler alemão (C-9), e por isso o número só serve para decidir se vale reabrir o casamento estreito do F5.17, nunca para promover nada. Não é um dos seis.',
        'F5.22');
