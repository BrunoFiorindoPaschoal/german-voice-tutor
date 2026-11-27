-- Bloco 25 — quem encerra a sessão, e por que a versão de formato subiu.
--
-- A sessão 15 durou 706 s e o `ended_by` dela é `end_session`. A 12 também:
-- os MESMOS 706 s, o mesmo motivo. O Bruno pediu para falar mais e não havia
-- timer nenhum para afrouxar — `idle_timeout_secs` é `None` desde sempre. O
-- que encerrava era o prompt, mandando a tutora chamar `end_session` assim
-- que o piso de `exit_min_duration_s = 600` caísse.
--
-- A ferramenta perdeu o poder de encerrar e virou `objectives_met`: ela
-- RELATA que o critério caiu, a tela avisa (visual e som), e a conversa
-- continua até o Bruno clicar em encerrar. Isso é texto de prompt, logo é
-- mudança de formato.
--
-- ### O que esta migration faz, e o que ela deliberadamente NÃO faz
--
-- Ela registra a versão 4 de `dois_blocos`. Ela **não** mexe no CHECK de
-- `sessions.ended_by`: o valor `end_session` continua válido porque as
-- sessões 11, 12 e 15 saíram com ele e o passado não se reescreve. O que
-- impede uma sessão NOVA de sair assim é a ferramenta não existir mais, e há
-- teste que exige isso — um CHECK aqui transformaria a leitura das três
-- sessões antigas em erro de banco.

INSERT INTO formato_versoes (formato, versao, mudou, desde) VALUES (
  'dois_blocos', 4,
  'A tutora NAO encerra mais a sessao. A ferramenta `end_session` virou '
  || '`objectives_met`: ela relata que o Abbruchkriterium caiu, emite o evento '
  || '`objetivos` no canal (aviso visual e sonoro na GUI) e a conversa CONTINUA. '
  || 'Quem encerra e o Bruno, pelo botao da GUI ou por Ctrl+C — logo `interrupt` '
  || 'deixou de ser excecao e virou o caminho normal de fim. O teto de 25 minutos '
  || 'saiu do prompt: ele era o escape de uma ferramenta que nao existe mais. '
  || 'A duracao de uma sessao v4 NAO e comparavel com a de uma v1-v3: nas v3 o '
  || 'modelo parava sozinho ao cruzar os 600 s (sessoes 12 e 15, ambas 706 s) e '
  || 'nas v4 a duracao e decisao do aluno. Junto vieram, no mesmo bump: a '
  || 'instrucao de memoria contavel (pelo menos dois fatos tocados no bloco de '
  || 'conversa, de dominios diferentes) e a leitura das duas chaves mortas do '
  || 'perfil (`lingua_materna`, `objetivo_nivel`), que estavam gravadas e nunca '
  || 'chegavam ao prompt desde o F6.10.',
  date('now')
);
