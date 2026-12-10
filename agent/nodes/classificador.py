"""Model classification and fusion with the code signals."""

from langgraph.runtime import Runtime

from agent.llm.client import LLMError, LLMQuotaExhausted
from agent.llm.schemas import ClassifierOutput
from agent.rules.output_guard import fold
from agent.state import AgentState, TurnContext


def _accepted_area(result: ClassifierOutput, ctx: TurnContext) -> str | None:
    # The model's area only counts with enough confidence and literal evidence.
    evidence = fold(result.area_evidencia or "").strip()
    if (
        result.area != "indefinida"
        and result.confianca >= ctx.deps.settings.area_min_confidence
        and evidence
        and evidence in fold(ctx.text)
    ):
        return result.area
    return None


def classificar(state: AgentState, runtime: Runtime[TurnContext]) -> dict:
    ctx = runtime.context
    try:
        result = ctx.deps.llm.classify(ctx.text)
    except LLMQuotaExhausted:
        return {"classificacao": None, "falha": True, "degradado": True}
    except LLMError:
        return {"classificacao": None, "falha": True}
    # Excerpts of the client text stay out of the state.
    model = result.model_dump(exclude={"area_evidencia", "data_pedida"})
    model["optout_confirmado"] = (
        result.intencao == "optout" and result.confianca >= ctx.deps.settings.min_confidence
    )
    update: dict = {"classificacao": model}
    # The area named by the lexicon wins (both areas named stays undefined);
    # the model only fills it when the text names none.
    if not state.get("area_do_codigo") and (area := _accepted_area(result, ctx)):
        update["area"] = area
    return update
