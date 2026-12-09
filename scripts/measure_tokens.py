"""Measure real token usage with at most 3 calls to Groq (spends quota).

Run from the repository root:  .venv\\Scripts\\python -m scripts.measure_tokens
Only token counts, finish reason and error class names are printed. All messages are fictitious.
"""

import re
from pathlib import Path

from agent.config import groq_api_key, load_settings
from agent.llm import prompts
from agent.llm.client import GroqLLMClient, LLMError
from agent.llm.schemas import Chunk, ClassifierOutput, ResponderOutput

FAQ = Path(__file__).resolve().parents[1] / "knowledge" / "faq-geral.md"


def sample_chunks() -> list[Chunk]:
    """Three real sections of the fictitious FAQ, the same top-3 size as the design."""
    sections = re.split(r"^## ", FAQ.read_text(encoding="utf-8"), flags=re.MULTILINE)[1:4]
    return [Chunk(id=f"faq-geral#{i}", texto=s.strip()) for i, s in enumerate(sections, 1)]


def main() -> None:
    api_key = groq_api_key()
    if not api_key:
        raise SystemExit("GROQ_API_KEY is not set in .env")
    client = GroqLLMClient(api_key=api_key, settings=load_settings())
    calls = [
        ("classifier (short)", prompts.classifier_messages("Oi, bom dia!"), ClassifierOutput),
        (
            "classifier (long)",
            prompts.classifier_messages(
                "Fui demitido ontem depois de cinco anos e não sei se o acerto veio certo. "
                "Queria marcar uma conversa na semana que vem."
            ),
            ClassifierOutput,
        ),
        (
            "responder",
            prompts.responder_messages("Qual é o horário de atendimento?", sample_chunks()),
            ResponderOutput,
        ),
    ]
    # No retries: one request each, and the first failure stops the run.
    for label, messages, output in calls:
        try:
            done = client.complete(messages, output)
        except LLMError as exc:
            print(f"{label}: failed ({type(exc).__name__})")
            break
        print(
            f"{label}: prompt={done.prompt_tokens} completion={done.completion_tokens} "
            f"reasoning={done.reasoning_tokens} total={done.total_tokens} "
            f"finish_reason={done.finish_reason}"
        )


if __name__ == "__main__":
    main()
