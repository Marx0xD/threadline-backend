"""LiteLLM-backed model invocation boundary.

Provider and model selection belongs to :mod:`.config`. This module is reserved
for provider-neutral call behavior, response handling, and provider errors when
the model integration is implemented.
"""
from app.features.ai_interaction.schemas import LLMResponse


class LLMProvider:
    async def generate(self, prompt: str) -> LLMResponse:
        pass
