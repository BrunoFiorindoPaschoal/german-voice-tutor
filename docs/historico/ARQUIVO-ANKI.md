# Arquivo: integração com o Anki (removida em 2026-10-16)

A pedido do Bruno, o tutor deixou de usar o Anki. Saíram:

- **Elicitação de alvos de produção**: agenda do dia a partir do deck (coorte
  congelada de 1.678 lemas, Listas A/B/C, partição A × B), alvos no prompt,
  `production_events`/`vivos`, detector de eco e de vazamento de alvo.
- **Criação de cards**: fila (`queue.py`), gate de pal/s, `review`/`push`,
  backup verificado, AnkiConnect.
- CLI `tutor anki *`, `tutor cohort *`, `tutor status`, `tutor eval echo`,
  `tutor session plan`; a página `/fila` da GUI; as seções de vivos/partição/gate
  do dashboard.

**Por quê:** complicava muito com pouco ganho. O foco passou a ser continuidade
entre sessões (memória) e correção explícita.

## Onde está

Tudo está na tag **`arquivo/anki-producao`** (e no branch de mesmo nome), no
commit imediatamente anterior à remoção. O banco com as 24 sessões e a coorte
também está lá (`data/tutor.db`).

## Como restaurar

```bash
git checkout arquivo/anki-producao -- tutor/anki tutor/planner/agenda.py \
    tutor/planner/particao.py tutor/planner/queries.py tutor/state/queries.py \
    tutor/evaluator/production.py tutor/evaluator/echo.py \
    tutor/evaluator/vazamento.py tutor/evaluator/qualidade.py \
    config/anki_mapping.yaml
```

Não basta trazer os arquivos de volta: `session/runner.py`, `planner/prompt.py`,
`evaluator/runner.py`, `cli/main.py`, `cli/session.py` e a GUI precisam voltar a
chamá-los (`git diff arquivo/anki-producao -- <arquivo>` mostra o que saiu). As
tabelas (`cohorts`, `production_events`, `session_targets`, `anki_write_queue`…)
continuam no schema; as views dos eixos do Anki foram derrubadas pela
`migrations/0069` e teriam de ser recriadas numa migration nova.
