from functools import lru_cache

from relay.adapters.ai.base import AIAdapter
from relay.adapters.ai.fake import FakeAdapter
from relay.adapters.ai.openai_compatible import OpenAICompatibleAdapter
from relay.config import Settings, get_settings


def build_adapter(settings: Settings) -> AIAdapter:
    if settings.ai_provider == "openai_compatible":
        return OpenAICompatibleAdapter(
            settings.ai_base_url,
            settings.ai_api_key.get_secret_value(),
            settings.ai_model,
            settings.ai_timeout_seconds,
        )
    if settings.ai_provider == "fake":
        return FakeAdapter()
    raise ValueError(f"unknown AI_PROVIDER {settings.ai_provider!r}")


@lru_cache
def get_ai_adapter() -> AIAdapter:
    return build_adapter(get_settings())
