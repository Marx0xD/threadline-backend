from pydantic import ValidationError

from app.features.ai_interaction.exceptions import LLMInvalidResponseError
from app.features.ai_interaction.prompt_builder import PromptBuilder
from app.features.ai_interaction.provider import LLMProvider
from app.features.ai_interaction.schemas import AIDebugAnalysis
from app.features.debug_context.contracts import DebugContext


class AIAnalysisService:
    """Orchestrates AI debugging analysis over a completed DebugContext."""

    def __init__(
        self,
        *,
        provider: LLMProvider,
        prompt_builder: PromptBuilder,
    ) -> None:
        self._provider = provider
        self._prompt_builder = prompt_builder

    async def analyze(
        self,
        *,
        debug_context: DebugContext,
    ) -> AIDebugAnalysis:
        try:
            prompt = self._prompt_builder.build(debug_context=debug_context)
            response = await self._provider.generate(prompt=prompt)
            analysis = AIDebugAnalysis.model_validate_json(response.content)

            return analysis
        except ValidationError as exc:
            raise LLMInvalidResponseError(
                "LLM response did not match the AIDebugAnalysis contract."
            ) from exc
