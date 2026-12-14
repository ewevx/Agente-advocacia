"""Runtime settings. Secrets come from the environment and are never logged."""

import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    model: str = "openai/gpt-oss-120b"
    reasoning_effort: str = "low"
    max_completion_tokens: int = 1024
    timeout_s: float = 20.0
    tpd_limit: int = 200_000
    degraded_ratio: float = 0.9
    # Provisional thresholds, to be calibrated against the scenarios.
    area_min_confidence: float = 0.7
    min_confidence: float = 0.7
    max_message_chars: int = 2000
    # Cosine similarity of the best passage. PROVISIONAL: measured on Windows with
    # evals/rag_calibracao.json; check on Render's Linux before the demo (step 6.1).
    rag_low: float = 0.855
    rag_high: float = 0.88
    # SQLite file, relative to the working directory; the folder is ignored by Git.
    db_path: str = "runtime/agente.db"


def load_settings() -> Settings:
    load_dotenv()
    return Settings(
        tpd_limit=int(os.getenv("GROQ_TPD_LIMIT") or Settings.tpd_limit),
        db_path=os.getenv("AGENTE_DB_PATH") or Settings.db_path,
    )


def groq_api_key() -> str | None:
    load_dotenv()
    return os.getenv("GROQ_API_KEY") or None
