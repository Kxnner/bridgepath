"""Load model and application settings from the project .env."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
SECRETS = Path.home() / ".config" / "bridgepath" / "openai.env"
# Default allowlist for optional cloud chat. The quickstart uses Ollama.
CLOUD_MODELS = "openai:gpt-6-luna"


def _settings() -> dict[str, str | None]:
    return {**dotenv_values(ROOT / ".env"), **{
        key: value for key, value in os.environ.items() if key.startswith("BRIDGEPATH_")
    }}


def case_data_dir(env: dict[str, str | None] | None = None) -> Path:
    settings = _settings() if env is None else env
    return ROOT / (settings.get("BRIDGEPATH_DATA_DIR") or "data/cases")


def check_cost(setting: str, value: str, env: dict[str, str | None]) -> None:
    allowed = {m.strip() for m in (env.get("BRIDGEPATH_CLOUD_MODELS") or CLOUD_MODELS).split(",")}
    if not value.startswith("ollama:") and value not in allowed:
        raise ValueError(f"{setting}={value!r} is not allowed. Use ollama:<model> or one of "
                         f"{sorted(allowed)} (BRIDGEPATH_CLOUD_MODELS).")


@dataclass(frozen=True)
class Config:
    model: str
    catalog: Path
    data_dir: Path
    embeddings: str = ""
    search_dir: Path | None = None
    temperature: float = 0
    web_port: int = 8000
    max_calls: int = 8
    model_timeout: float = 180
    turn_timeout: float = 300
    session_ttl: float = 1800
    catalog_inline_limit: int = 48
    env: dict[str, str | None] = field(default_factory=dict, repr=False)

    @classmethod
    def load(cls, *, load_secrets: bool = True) -> "Config":
        env = _settings()
        model = (env.get("BRIDGEPATH_LLM") or "").strip()
        secrets = dotenv_values(SECRETS) if model and load_secrets and SECRETS.is_file() else {}
        for key, value in secrets.items():
            if value:
                os.environ.setdefault(key, value)
        for key, value in env.items():
            if value is not None and not key.startswith("BRIDGEPATH_"):
                os.environ.setdefault(key, value)

        def setting(name: str, default: str = "") -> str:
            return env.get(f"BRIDGEPATH_{name}") or default

        embeddings = setting("EMBEDDINGS").strip() if model else ""
        if model:
            for name, value in (("LLM", model), ("EMBEDDINGS", embeddings)):
                provider, _, model_name = value.partition(":")
                if not provider or not model_name:
                    raise ValueError(f"Set BRIDGEPATH_{name} in .env to <provider>:<model>.")
                check_cost(f"BRIDGEPATH_{name}", value, env)
        config = cls(
            model=model, embeddings=embeddings, env=env,
            search_dir=ROOT / setting("SEARCH_DIR", "data/search"),
            catalog=ROOT / setting("CATALOG", "catalog/katalog.rl"),
            data_dir=case_data_dir(env),
            temperature=float(setting("LLM_TEMPERATURE", "0")),
            web_port=int(setting("WEB_PORT", "8000")),
            max_calls=int(setting("MAX_CALLS", "8")),
            model_timeout=float(setting("MODEL_TIMEOUT", "180")),
            turn_timeout=float(setting("TURN_TIMEOUT", "300")),
            session_ttl=float(setting("SESSION_TTL", "1800")),
            catalog_inline_limit=int(setting("CATALOG_INLINE_LIMIT", "48")),
        )
        if config.max_calls < 2 or not all(
            0 < timeout < float("inf") for timeout in
            (config.model_timeout, config.turn_timeout, config.session_ttl)
        ):
            raise ValueError("Set positive timeouts and BRIDGEPATH_MAX_CALLS >= 2.")
        if config.catalog_inline_limit < 0:
            raise ValueError("Set BRIDGEPATH_CATALOG_INLINE_LIMIT >= 0.")
        return config
