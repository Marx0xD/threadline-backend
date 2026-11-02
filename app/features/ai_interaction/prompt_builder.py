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

            SOURCE LOCATION ANALYSIS
            - Identify the failing file, function, and executed line number when
              Python traceback evidence establishes them.
            - Identify other relevant application files and functions from the
              traceback when they help explain the failure path.
            - Explain the exception and its likely cause using the supplied
              exception, traceback, runtime, and diagnostic evidence.
            - Distinguish the exception origin from the HTTP entry-point handler.
            - Reference the supporting runtime event IDs in evidence_refs.
            - Never invent a file path, function name, line number, or event ID.
            - State explicitly when the evidence cannot establish an exact source
              location.
            - Treat source locations with evidence_source=python_traceback and
              line_semantics=executed_line as primary location evidence.
            - Treat code.lineno represented by line_semantics=function_definition
              as a function definition line, not the exact exception line.
            - Runtime traceback locations remain valid evidence even when no source
              snapshot or relevant_source_symbols are available.
            - Put confirmed source-location conclusions in key_findings and cite
              their event IDs in evidence_refs.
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
