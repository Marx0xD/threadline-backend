from features.debug_context.schemas import DebugContext


class PromptBuilder:
    """Build the prompt used for Threadline debugging analysis."""

    def build(
        self,
        *,
        debug_context: DebugContext,
    ) -> str:
        ...