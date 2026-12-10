"""Measure real token usage with at most 4 calls to Groq (spends quota).

Run from the repository root:  .venv\\Scripts\\python -m scripts.measure_tokens
Needs the embedding model (python -m agent.rag.download_model). Only token counts, finish
reason, passage ids and error class names are printed. All messages are fictitious.
"""

from agent.config import groq_api_key, load_settings
from agent.llm import prompts
from agent.llm.client import GroqLLMClient, LLMError
from agent.llm.schemas import Chunk, ClassifierOutput, ResponderOutput
from agent.rag.corpus import load_sections
from agent.rag.embedder import OnnxEmbedder
from agent.rag.retriever import TOP_K, Retriever

QUESTION = "Qual é o horário de atendimento?"


def largest_chunks() -> list[Chunk]:
    """The biggest passages of the base: the most the responder can be sent."""
    sections = sorted(load_sections(), key=lambda s: len(s.titulo) + len(s.texto), reverse=True)
    return [Chunk(id=s.id, titulo=s.titulo, texto=s.texto) for s in sections[:TOP_K]]


def main() -> None:
    api_key = groq_api_key()
    if not api_key:
        raise SystemExit("GROQ_API_KEY is not set in .env")
    retrieved = Retriever(OnnxEmbedder())(QUESTION, "indefinida")
    largest = largest_chunks()
    for name, chunks in (("retrieved", retrieved), ("largest", largest)):
        print(f"{name}: {', '.join(c.id for c in chunks)}")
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
            "responder (retrieved top-3)",
            prompts.responder_messages(QUESTION, retrieved),
            ResponderOutput,
        ),
        (
            "responder (3 largest)",
            prompts.responder_messages(QUESTION, largest),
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
