-- Fase 6, bloco 12. Quem lançou a sessão faz parte da configuração de latência.
--
-- === Por quê ==============================================================
-- C-F3-12: trocar modelo, voz, taxa ou dispositivo invalida o baseline
-- inteiro, e `latency.comparaveis()` põe isso em código comparando um
-- dicionário de campos. Uma sessão lançada pela GUI roda com um
-- `ThreadingTCPServer` vivo no mesmo processo pai, um subprocesso a mais, e
-- uma thread por conexão SSE lendo `live.jsonl` de 0,4 em 0,4 segundo.
--
-- **Não presumir que isso custa zero é o ponto.** 94 % da latência está em
-- `rede_e_modelo`, que é rede e inferência; o servidor não participa daquela
-- parcela por construção. Mas `fila_de_saida` é código nosso rodando na mesma
-- máquina, e `rede_e_modelo` já varia 3,7× dentro da run 2 sem ninguém saber
-- por quê. Uma run de GUI comparada com as runs 1–3 poderia mostrar diferença
-- e ninguém saberia se é o servidor ou a variância que nunca foi caracterizada.
--
-- Medir o custo exigiria N rodadas na MESMA config com e sem GUI, que é
-- exatamente o que o §3 desta fase disse que não foi feito para o estéreo.
-- Então **recusar**, que o enunciado declara aceitável: `latency compare`
-- entre uma run de GUI e uma de CLI sai como incomparável, com o campo que
-- difere nomeado.
--
-- === Por que as seis runs existentes viram 'cli', e não NULL ==============
-- NULL diria «não sabemos», e sabemos: as runs 1 a 6 são das sessões 7 a 12,
-- todas lançadas do terminal, todas antes de a GUI existir. Um NULL aqui
-- tornaria as seis incomparáveis entre si — o baseline inteiro perdido para
-- registrar uma dúvida que não existe.

PRAGMA foreign_keys = ON;

ALTER TABLE latency_runs
  ADD COLUMN lancado_por TEXT NOT NULL DEFAULT 'cli'
     CHECK (lancado_por IN ('cli', 'gui'));
