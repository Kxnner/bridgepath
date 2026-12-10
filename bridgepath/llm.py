"""Configure LangChain and the Ollama-specific options."""

import json
import os
import urllib.request
from urllib.parse import urlsplit

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langchain_core.rate_limiters import InMemoryRateLimiter
from langchain_core.runnables import Runnable
from pydantic import BaseModel, TypeAdapter

from bridgepath.config import Config
from bridgepath.usage import UsageLog


def ollama_url() -> str:
    return os.getenv("OLLAMA_BASE_URL") or "http://127.0.0.1:11434"


def local_ollama(config: Config) -> bool:
    url = urlsplit(ollama_url())
    return (url.scheme in {"http", "https"}
            and url.hostname in {"127.0.0.1", "localhost", "::1"} and url.username is None
            and all(model.startswith("ollama:") and not model.lower().endswith((":cloud", "-cloud"))
                    for model in (config.model, config.embeddings)))


_limiters: dict[float, InMemoryRateLimiter] = {}


def _rate_limiter(config: Config) -> InMemoryRateLimiter | None:
    """One shared limiter per process so all calls stay under the provider's requests per minute."""
    rpm = float(config.env.get("BRIDGEPATH_LLM_RPM") or 0)
    if rpm <= 0:
        return None
    return _limiters.setdefault(rpm, InMemoryRateLimiter(
        requests_per_second=rpm / 60, check_every_n_seconds=0.1, max_bucket_size=1))


def get_chat_model(config: Config, *, triage: bool = False) -> BaseChatModel:
    # OpenAI reasoning models accept only their default temperature.
    options = {} if config.model.startswith("openai:") else {"temperature": config.temperature}
    if config.model.startswith("ollama:"):
        options.update(
            base_url=ollama_url(),
            num_ctx=int(config.env.get("BRIDGEPATH_LLM_NUM_CTX") or "8192"),
            num_predict=int(config.env.get("BRIDGEPATH_LLM_TRIAGE_NUM_PREDICT") or "32")
            if triage else int(config.env.get("BRIDGEPATH_LLM_NUM_PREDICT") or "512"),
            reasoning=False if triage else TypeAdapter(bool).validate_python(
                config.env.get("BRIDGEPATH_LLM_REASONING") or "false"
            ),
            keep_alive=config.env.get("BRIDGEPATH_LLM_KEEP_ALIVE") or "10m",
            client_kwargs={"trust_env": False, "timeout": config.model_timeout},
        )
    else:
        options.update(timeout=config.model_timeout, max_retries=2, callbacks=[UsageLog(config.model)],
                       max_tokens=int(config.env.get("BRIDGEPATH_LLM_MAX_TOKENS") or "1024"),
                       rate_limiter=_rate_limiter(config))
        # OpenAI reasoning models allow function calls in Chat Completions only with "none".
        if effort := config.env.get("BRIDGEPATH_LLM_REASONING_EFFORT"):
            options["reasoning_effort"] = effort
    return init_chat_model(config.model, **options)


def bind_models(config: Config, schemas: list[type[BaseModel]],
                crisis: type[BaseModel]) -> tuple[Runnable, Runnable]:
    triage = get_chat_model(config, triage=True).with_structured_output(crisis)
    agent = get_chat_model(config).bind_tools(schemas)
    if config.model.startswith("ollama:"):
        return triage.bind(stream=False), agent.bind(stream=False)
    return triage, agent


KEYS = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY",
        "google_genai": "GOOGLE_API_KEY", "mistralai": "MISTRAL_API_KEY"}


def _ollama_capabilities(model: str) -> list[str]:
    request = urllib.request.Request(f"{ollama_url()}/api/show", method="POST",
                                     data=json.dumps({"model": model}).encode(),
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.load(response).get("capabilities", [])


def check_models(config: Config) -> list[str]:
    """Problems that would make every chat turn fail, found before the server starts.

    Free checks only: Ollama metadata and whether cloud API keys are set.
    """
    problems = []
    for setting, value, needed in (("BRIDGEPATH_LLM", config.model, "tools"),
                                   ("BRIDGEPATH_EMBEDDINGS", config.embeddings, "embedding")):
        provider, _, model = value.partition(":")
        if provider == "ollama":
            try:
                if needed not in _ollama_capabilities(model):
                    problems.append(f"{setting}: Ollama model {model!r} lacks {needed!r} support.")
            except OSError:
                problems.append(f"{setting}: Ollama at {ollama_url()} has no model {model!r}. "
                                f"Start Ollama and run: ollama pull {model}")
        elif provider in KEYS and not os.getenv(KEYS[provider]):
            problems.append(f"{setting}: set {KEYS[provider]} for {provider}.")
    return problems
