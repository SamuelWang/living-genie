"""The single chat model the backend talks to, chosen by config.

Only one provider is active at a time (`CHAT_PROVIDER` + `CHAT_MODEL`); switching between the
local model and a closed-source API, or between vendors, is a config change and a restart. Users
never see which provider is in use.
"""

from functools import lru_cache
from typing import Any

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

from app.settings import get_settings


@lru_cache
def get_chat_model() -> BaseChatModel:
    settings = get_settings()
    kwargs: dict[str, Any] = {"temperature": settings.chat_temperature}
    if settings.chat_provider == "ollama":
        kwargs["base_url"] = settings.ollama_url
    elif settings.chat_api_key is not None:
        kwargs["api_key"] = settings.chat_api_key
    return init_chat_model(
        settings.chat_model, model_provider=settings.chat_provider, **kwargs
    )
