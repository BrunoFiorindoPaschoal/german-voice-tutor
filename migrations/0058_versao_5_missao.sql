-- Fase 7, bloco 9 — o bump de `formato_versao` (4 -> 5), fechando os blocos
-- 4 a 8 num changelog só.
--
-- Por que um bump SÓ, no fim, e não um por bloco: os blocos 4-8 mexem no
-- mesmo prompt (`_METODE`, `_verstehen_de`, `_mission_de`) e no mesmo
-- schema (`session_blocks`, `feedback_movements`, `mission_scenarios`).
-- Uma sessão só pode nascer depois que TODOS eles estiverem no lugar — bump
-- no meio criaria uma versão que nenhuma sessão vai usar (nenhuma roda até
-- o fim do Bloco 9, STOP POINT B). `migrations/0056_mission_scenarios.sql`
-- já dizia isso explicitamente no rodapé, apontando para cá.

INSERT INTO formato_versoes (formato, versao, mudou, desde) VALUES
('dois_blocos', 5,
 'Fase 7 inteira (blocos 4-8): feedback_movements substitui o teto fixo de recasts por instrumento medido (kind recast/esclarecimento, precisao ainda nao rotulada a mao); _METODE perde o teto de 2 recasts por turno e ganha regra de esclarecimento (RUckfrage), regra de forma nao bloquear compreensao automaticamente, e regra de nao preencher a frase pelo aluno; mission_scenarios + session_missions + kind=mission dao a missao TBLT como alternativa ao drill de gramatica, mutuamente exclusiva com grammatik no bloco do meio, com 6 cenarios versionados (nunca gerados por LLM); MARCA_AQUECIMENTO_MISSAO_DE e MARCA_MISSAO_DE sao frases novas, proprias da missao; limiar de _verstehen_de regra (a) caiu de MINDESTENS DREIMAL para MINDESTENS ZWEIMAL, medido contra as 35 linhas historicas (5,7% -> 25,7% de cumprimento); eixo forma x funcao (v_forma_funcao) mapeia error_events.severity, com ressalva de uma engine so na legenda. dois_blocos/v4 (sessoes 16, 18) continua comparavel a si mesma -- nada do que rodou nela mudou retroativamente.',
 date('now'));
