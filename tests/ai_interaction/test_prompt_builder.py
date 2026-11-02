from typing import cast

from app.features.ai_interaction.prompt_builder import PromptBuilder
from app.features.debug_context.contracts import DebugContext


class _DebugContextStub:
    def model_dump_json(self, *, indent: int) -> str:
        assert indent == 2
        return "{}"


def test_prompt_requires_evidence_backed_source_location_analysis() -> None:
    prompt = PromptBuilder().build(
        debug_context=cast(DebugContext, _DebugContextStub()),
    )

    assert "Identify the failing file, function, and executed line number" in prompt
    assert "Distinguish the exception origin from the HTTP entry-point" in prompt
    assert "Never invent a file path, function name, line number" in prompt
    assert "function definition line, not the exact exception line" in prompt
    assert "Reference the supporting runtime event IDs" in prompt
