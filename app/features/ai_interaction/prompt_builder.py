import json

from app.features.ai_interaction.schemas import AIDebugAnalysis
from app.features.debug_context.contracts import DebugContext


class PromptBuilder:
    """Build the prompt used for Threadline debugging analysis."""

    def build(
        self,
        *,
        debug_context: DebugContext,
    ) -> str:
        base_prompt = """
            THREADLINE DEBUG ANALYSIS

            ROLE
            You are Threadline's debugging analysis model.
            Interpret the supplied DebugContext using only the evidence provided.

            RULES
            - Use only supplied evidence.
            - Do not invent runtime, database, error, or source facts.
            - Distinguish deterministic findings from AI hypotheses.
            - Reference evidence IDs for supported conclusions.
            - State uncertainty when evidence is insufficient.
            - Recommend the next investigation when appropriate.
            - Return only the requested structured output.
            """.strip()

        context_json = debug_context.model_dump_json(indent=2)
        output_schema = json.dumps(
            AIDebugAnalysis.model_json_schema(),
            indent=2,
        )

        return f"""
            {base_prompt}

            DEBUG CONTEXT

            {context_json}

            OUTPUT CONTRACT

            Return JSON matching this schema:

            {output_schema}

            Return JSON matching AIDebugAnalysis.
            """.strip()
