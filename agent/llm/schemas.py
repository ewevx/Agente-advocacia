"""Structured outputs of the classifier and the responder (ARQUITETURA.md, section b)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Intent = Literal[
    "informacao", "agendar", "remarcar", "cancelar", "merito", "humano",
    "honorarios", "fora_escopo", "optout", "saudacao", "outro",
]
Area = Literal["trabalhista", "familia", "indefinida"]


class ClassifierOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    intencao: Intent
    area: Area
    area_evidencia: str | None
    risco: bool
    emocao_forte: bool
    prazo: bool
    data_pedida: str | None
    confianca: float = Field(ge=0, le=1)


class ResponderOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    resposta: str
    fontes: list[str]
    suportada: bool


class Chunk(BaseModel):
    """A passage of the knowledge base, identified as `file#section`."""

    id: str
    texto: str
    titulo: str = ""
    score: float = 0.0  # cosine similarity; used by code only, never sent to the model


def strict_json_schema(model: type[BaseModel]) -> dict:
    """JSON schema in the shape accepted by Groq strict mode.

    All fields required, no extra properties, nullable fields as type unions.
    Ranges are dropped here and still enforced by pydantic on the reply.
    """
    schema = model.model_json_schema()
    schema.pop("title", None)
    schema.pop("description", None)
    schema["additionalProperties"] = False
    schema["required"] = list(schema["properties"])
    for prop in schema["properties"].values():
        for key in ("title", "minimum", "maximum"):
            prop.pop(key, None)
        if "anyOf" in prop:
            prop["type"] = [option["type"] for option in prop.pop("anyOf")]
    return schema
