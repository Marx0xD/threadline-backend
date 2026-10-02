import litellm
from features.ai_interaction import LLMProvider
from features.ai_interaction.config import AISettings
from features.ai_interaction.exceptions import (
    LLMAuthenticationError,
    LLMInvalidResponseError,
    LLMRateLimitError,
    LLMRequestError,
    LLMTimeoutError,
)
from features.ai_interaction.schemas import LLMResponse, LLMUsage
from litellm import acompletion


class LiteLLMProvider(LLMProvider):
    def __init__(self, settings: AISettings):
        self.settings = settings

    async def generate(self, prompt: str)-> LLMResponse:
        try:
            response = await acompletion(
                model=self.settings.model,
                api_key=self.settings.api_key.get_secret_value(),
                messages=[
                    {
                        "role": "user",
                        "content": prompt,
                    }
                ],
                temperature=self.settings.temperature,
                timeout=self.settings.timeout_seconds,
                max_tokens=self.settings.max_output_tokens,
            )

            if not response.choices:
                raise LLMInvalidResponseError(
                    "LLM response contained no completion choices."
                )

            choice = response.choices[0]

            if choice.message is None:
                raise LLMInvalidResponseError(
                    "LLM response choice contained no message."
                )

            if not choice.message.content:
                raise LLMInvalidResponseError(
                    "LLM response message contained no content."
                )

            usage = None

            if response.usage is not None:
                usage = LLMUsage(
                    input_tokens=response.usage.prompt_tokens,
                    output_tokens=response.usage.completion_tokens,
                    total_tokens=response.usage.total_tokens,
                )

            # Map into LLMResponse here.
            return LLMResponse(
                content = choice.message.content,
                model = response.model,
                finish_reason = choice.finish_reason,
                usage = usage
            )

        except LLMInvalidResponseError:
            raise

        except litellm.RateLimitError as exc:
            raise LLMRateLimitError(
                "LLM provider rate limit exceeded."
            ) from exc

        except litellm.AuthenticationError as exc:
            raise LLMAuthenticationError(
                "LLM provider authentication failed."
            ) from exc

        except litellm.Timeout as exc:
            raise LLMTimeoutError(
                "LLM provider request timed out."
            ) from exc

        except litellm.APIError as exc:
            raise LLMRequestError(
                "LLM provider API request failed."
            ) from exc