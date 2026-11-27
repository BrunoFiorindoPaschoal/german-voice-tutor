"""Resolução do modelo Gemini + chamada com retry e degradação para o fallback.

Os nomes dos modelos NÃO ficam no código: vêm de `GEMINI_MODEL_PRIMARY` e
`GEMINI_MODEL_FALLBACK` (env var ou `.env`). Motivo prático: a cota gratuita é
por modelo, e um alias tipo `-latest` pode apontar para um modelo com cota
apertada — foi o que estourou na primeira rodada do teste §10.

Nunca validamos o formato da chave nem do nome do modelo — passamos a string
adiante e deixamos a API decidir.
"""

from __future__ import annotations

import os
import pathlib
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent

# Sem nomes de modelo hardcoded aqui. Se o .env não trouxer nada, o script para
# e diz o que falta — melhor que rodar 20 áudios no modelo errado.
_ENV_PRIMARY = "GEMINI_MODEL_PRIMARY"
_ENV_FALLBACK = "GEMINI_MODEL_FALLBACK"


def load_env(name: str, default: str | None = None) -> str | None:
    """Env var de verdade tem precedência sobre o `.env` do projeto."""
    val = os.environ.get(name)
    if val:
        return val.strip().strip('"').strip("'")
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            if k.strip() == name:
                v = v.strip().strip('"').strip("'")
                if v:
                    return v
    return default


def load_key(name: str) -> str:
    key = load_env(name)
    if not key:
        raise SystemExit(f"{name} ausente no .env")
    return key


def resolve_models(override: str | None = None) -> list[str]:
    """Ordem de tentativa: primário, depois fallback. `override` ignora ambos."""
    if override:
        return [override]
    models = [load_env(_ENV_PRIMARY), load_env(_ENV_FALLBACK)]
    out: list[str] = []
    for m in models:
        if m and m not in out:
            out.append(m)
    if not out:
        raise SystemExit(
            f"Defina {_ENV_PRIMARY} (e de preferência {_ENV_FALLBACK}) no .env, "
            "ou passe --gemini-model."
        )
    return out


def _is_quota(msg: str) -> bool:
    return "429" in msg or "RESOURCE_EXHAUSTED" in msg or "quota" in msg.lower()


def _is_missing_model(msg: str) -> bool:
    return "404" in msg or "NOT_FOUND" in msg or "not found" in msg.lower()


def generate(client, models: list[str], *, contents, config,
             note=lambda _msg: None, attempts: int = 3) -> tuple[object, str]:
    """Chama o primeiro modelo que responder. Devolve (resposta, modelo usado).

    Cota estourada → espera e tenta de novo; esgotadas as tentativas, cai para o
    próximo modelo da lista. Modelo inexistente → cai direto, sem esperar.
    Qualquer outro erro sobe: não é o nosso problema mascarar.
    """
    last: Exception | None = None
    for model in models:
        for attempt in range(attempts):
            try:
                return client.models.generate_content(
                    model=model, contents=contents, config=config), model
            except Exception as exc:
                msg = str(exc)
                last = exc
                if _is_missing_model(msg):
                    note(f"modelo {model} não encontrado, tentando o próximo")
                    break
                if not _is_quota(msg):
                    raise
                if attempt == attempts - 1:
                    note(f"cota esgotada em {model}, tentando o próximo")
                    break
                wait = 15 * (attempt + 1)
                note(f"{model}: rate limit, aguardando {wait}s")
                time.sleep(wait)
    raise RuntimeError(
        f"Gemini indisponível em todos os modelos {models}: {last}") from last
