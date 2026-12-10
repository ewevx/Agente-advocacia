"""Split knowledge/*.md into passages and fingerprint the base. No model needed."""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from agent.rules.output_guard import fold

KNOWLEDGE_DIR = Path(__file__).resolve().parents[2] / "knowledge"
# Bump when the way passages are cut or embedded changes: the index must be rebuilt.
CORPUS_FORMAT = "1"


@dataclass(frozen=True)
class Section:
    """One `##` section: id `file#slug`, with the title kept for the citation."""

    id: str
    titulo: str
    area: str
    texto: str


def slugify(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", fold(title)).strip("-")


def area_of(file_stem: str) -> str:
    for area in ("trabalhista", "familia"):
        if file_stem.endswith(f"-{area}"):
            return area
    return "geral"


def _read(path: Path) -> str:
    # Universal newlines: the same text, and hash, on Windows and Linux.
    return path.read_text(encoding="utf-8")


def load_sections(directory: Path = KNOWLEDGE_DIR) -> list[Section]:
    sections = []
    for path in sorted(directory.glob("*.md")):
        # Everything before the first `##` is header and notice, not content.
        for block in re.split(r"(?m)^## ", _read(path))[1:]:
            title, _, body = block.partition("\n")
            sections.append(
                Section(
                    id=f"{path.stem}#{slugify(title)}",
                    titulo=title.strip(),
                    area=area_of(path.stem),
                    texto=body.strip(),
                )
            )
    ids = [section.id for section in sections]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate section ids in the knowledge base")
    return sections


def base_hash(directory: Path = KNOWLEDGE_DIR) -> str:
    digest = hashlib.sha256(CORPUS_FORMAT.encode())
    for path in sorted(directory.glob("*.md")):
        digest.update(f"\0{path.name}\0{_read(path)}".encode())
    return digest.hexdigest()
