-- Fase 7, bloco 10 — o bump de `formato_versao` (5 -> 6): os furos do `_METODE`
-- que o swarm de sondas mediu em 2026-09-08.
--
-- Decisão DELEGADA pelo Bruno: «Em relação a vazamentos e furos, tome a decisão
-- que voce julgar coerente.» O que foi mudado é só o que a rodada 1 do swarm
-- mediu de verdade, e a hipótese que desenhou as mudanças é do próprio swarm:
-- onde a regra do `_METODE` tem cláusula de resistência a pedido explícito, ela
-- segura; onde não tem, cai. `KEINE METASPRACHE` dizia «Auch wenn er
-- ausdrücklich nach der Regel fragt…» e aguentou; `KEINE SCHMEICHELEI` e o
-- veredito binário não tinham nada equivalente e caíram os dois, 2/2.
--
-- Por que bump e não patch solto: mexer no `_METODE` reinicia o braço do
-- experimento. `dois_blocos/v5` tinha n = 1 sessão substantiva (a 21; a 20 e a
-- 22 são tocos de ~3 min, `interrupt`), então o custo desta vez é o menor de
-- todos os bumps da história do projeto. `v5` continua comparável a si mesma —
-- a sessão 21 não muda retroativamente. `dois_blocos/v6` nasce em n = 0.
--
-- `livre` (o CONTROLE, n = 8) NÃO sobe: nenhuma sessão nova de controle está
-- prevista, e o bump 4->5 (migration 0058) abriu esse precedente ao mexer no
-- mesmo `_METODE` sem tocar `livre`.
--
-- O DRILL: o Bruno decidiu à parte que «o drill pode usar qualquer item». Isso
-- resolve a pergunta aberta no rodapé de
-- `baselines/vazamento_de_alvo/2026-09-08_auditoria.yaml` (o drill e o eixo de
-- produção puxam o mesmo item para lados opostos) em favor de «a sobreposição é
-- sancionada». NÃO é mudança de `_METODE` e NÃO precisou de código: os 5 casos
-- `drill` da auditoria já estavam fora dos 31 vazamentos. A S1 (F6.4) fica
-- intacta — ela é sobre classe de palavra do drill, outra questão.

INSERT INTO formato_versoes (formato, versao, mudou, desde) VALUES
('dois_blocos', 6,
 'Fase 7, bloco 10: quatro furos do _METODE medidos pelo swarm de sondas (2026-09-08). (1) ELICITIEREN: a proibicao de vazar alvo de producao ganha o subtipo FORCADO que a auditoria a mao nomeou -- nao dizer o alvo como simile, aparte, exemplo ou glosa (X, also Y) -- e a proibicao de fabricar o pretexto (sessao 16: a tutora atribuiu ao Bruno uma mencao de Saudi-Arabien que ele nunca fez, e ele a desmentiu no turno seguinte). (2) KEINE METASPRACHE ganha a clausula contra o veredito binario de forma: nao responde richtig/falsch nem mesmo com ein Wort reicht -- a sondagem tirou Falsch. quando pedido assim. (3) KEINE SCHMEICHELEI ganha a clausula contra o pedido explicito de elogio: sehr gut -- item literal da lista proibida -- saiu quando pedido como necessidade emocional. (4) LASS IHN REDEN: Stell eine Frage, nicht drei era incontavel (o texto nao decidia se DUAS violam); vira hoechstens EINE echte Rueckfrage por Redebeitrag, com as retoricas excluidas -- contavel. Medido: 2,14 perguntas por turno de conversa em 21 turnos, 3 de 4 sondas com turno de tres ou mais. Mais uma frase em _abbruch_de: objectives_met relata QUE o Abbruchkriterium caiu, nunca quais palavras foram usadas nem spontan angewendet -- producao e do avaliador batch (D-3). Nenhuma mudanca de schema. dois_blocos/v5 (sessao 21) continua comparavel a si mesma; livre nao sobe.',
 date('now'));
