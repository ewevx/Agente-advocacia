"""Retrieval, citation and thresholds, with a fake embedder and a fake LLM (no network)."""

import json
import shutil
import zlib
from pathlib import Path

import numpy as np
import pytest

from agent import messages
from agent.config import Settings
from agent.graph import Agent
from agent.llm.client import FakeLLMClient, LLMQuotaExhausted, LLMTimeout, TokenCounter
from agent.llm.schemas import Chunk
from agent.nodes.informacao import literal_reply
from agent.rag import model
from agent.rag.build_index import build
from agent.rag.corpus import KNOWLEDGE_DIR, base_hash, load_sections
from agent.rag.embedder import Embedder, OnnxEmbedder, XlmRobertaTokenizer
from agent.rag.retriever import INDEX_DIR, Retriever
from agent.rules.output_guard import check_output
from agent.state import CodeSignals, Deps

ROOT = Path(__file__).resolve().parents[1]
SECTIONS = load_sections()
SETTINGS = Settings(rag_low=0.5, rag_high=0.8)
needs_model = pytest.mark.skipif(not model.is_downloaded(), reason="embedding model not downloaded")


class FakeEmbedder(Embedder):
    """Bag of words in 64 buckets; keeps the texts it received."""

    def __init__(self):
        self.seen: list[str] = []

    def _encode(self, texts):
        self.seen += texts
        vectors = np.zeros((len(texts), 64), dtype=np.float32)
        for row, text in enumerate(texts):
            for word in text.lower().split()[1:]:  # skip the prefix
                vectors[row, zlib.crc32(word.encode()) % 64] += 1
        return vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-9)


# --- prefixes and truncation


def test_prefixes_for_query_and_passage():
    embedder = FakeEmbedder()
    embedder.embed_query("oi")
    embedder.embed_passages(["a", "b"])
    assert embedder.seen == ["query: oi", "passage: a", "passage: b"]


def test_prefixes_are_written_in_one_place_only():
    for path in (ROOT / "agent").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if path.name != "embedder.py":
            assert '"query: ' not in text and '"passage: ' not in text, path


@pytest.fixture(scope="module")
def tiny_tokenizer(tmp_path_factory):
    """A throwaway SentencePiece model trained in the test: no download."""
    import sentencepiece

    path = tmp_path_factory.mktemp("spm") / "tiny.model"
    with path.open("wb") as handle:
        sentencepiece.SentencePieceTrainer.train(
            sentence_iterator=iter(["a b c d"] * 50),
            model_writer=handle,
            model_type="char",
            vocab_size=20,
            hard_vocab_limit=False,
            minloglevel=2,
        )
    return XlmRobertaTokenizer(path), sentencepiece.SentencePieceProcessor(model_file=str(path))


def test_message_over_the_token_limit_is_cut_without_error(tiny_tokenizer):
    ids = tiny_tokenizer[0].encode("a " * 3000)
    assert len(ids) == model.MAX_TOKENS
    assert (ids[0], ids[-1]) == (0, 2)


def test_token_ids_are_shifted_and_special_tokens_added(tiny_tokenizer):
    tokenizer, raw = tiny_tokenizer
    pieces = raw.encode("a b Ж", out_type=int)  # the last letter is unknown
    assert 0 in pieces
    assert tokenizer.encode("a b Ж") == [0, *[p + 1 if p else 3 for p in pieces], 2]


# --- corpus and versioned index


def test_one_passage_per_section_of_knowledge_only():
    headings = sum(
        line.startswith("## ")
        for path in KNOWLEDGE_DIR.glob("*.md")
        for line in path.read_text(encoding="utf-8").splitlines()
    )
    assert len(SECTIONS) == headings
    assert {s.area for s in SECTIONS} == {"trabalhista", "familia", "geral"}
    assert not any(s.id.startswith("roteamento") for s in SECTIONS)


def test_versioned_index_matches_the_knowledge_base():
    """Fails when knowledge/ changes: run python -m agent.rag.build_index."""
    meta = json.loads((INDEX_DIR / "index.json").read_text(encoding="utf-8"))
    assert meta["base_hash"] == base_hash(), "knowledge/ changed: rebuild the index"
    assert meta["revision"] == model.REVISION
    assert [s["id"] for s in meta["sections"]] == [s.id for s in SECTIONS]
    assert np.load(INDEX_DIR / "vectors.npy").shape == (len(SECTIONS), 384)


def test_hash_follows_the_content_not_the_line_endings(tmp_path):
    copy = tmp_path / "knowledge"
    shutil.copytree(KNOWLEDGE_DIR, copy)
    target = copy / "faq-geral.md"
    text = target.read_text(encoding="utf-8")
    target.write_bytes(text.replace("\n", "\r\n").encode("utf-8"))
    assert base_hash(copy) == base_hash()
    target.write_text(text + "\n## Nova\nSeção.\n", encoding="utf-8")
    assert base_hash(copy) != base_hash()


# --- retriever


@pytest.fixture(scope="module")
def retriever(tmp_path_factory):
    index = tmp_path_factory.mktemp("index")
    build(FakeEmbedder(), index_dir=index)
    return Retriever(FakeEmbedder(), index_dir=index)


def test_top_3_best_first_with_scores(retriever):
    found = retriever("Qual é o horário de atendimento?", "indefinida")
    assert len(found) == 3
    assert [c.score for c in found] == sorted((c.score for c in found), reverse=True)
    assert found[0].score > 0


@pytest.mark.parametrize("area", ["trabalhista", "familia"])
def test_known_area_searches_that_area_and_general(retriever, area):
    allowed = {s.id for s in SECTIONS if s.area in (area, "geral")}
    assert {c.id for c in retriever("consulta", area, k=100)} == allowed


def test_index_of_another_revision_is_refused():
    with pytest.raises(ValueError):
        Retriever(FakeEmbedder(), revision="outra")


# --- information node


def chunk(score, n=1):
    return Chunk(id=f"faq-geral#s{n}", titulo=f"Título {n}?", texto=f"Texto {n}.", score=score)


def classified(intencao="informacao"):
    return {
        "intencao": intencao, "area": "indefinida", "area_evidencia": None, "risco": False,
        "emocao_forte": False, "prazo": False, "data_pedida": None, "confianca": 0.9,
    }


def answered(*fontes):
    return {"resposta": "Resposta.", "fontes": list(fontes), "suportada": True}


def run(*script, chunks, counter=None, strong=()):
    llm = FakeLLMClient(script, counter=counter)
    deps = Deps(
        llm=llm,
        settings=SETTINGS,
        guard=lambda text: CodeSignals(frozenset(strong)),
        retriever=lambda text, area: list(chunks),
    )
    return Agent(deps).chat("a", "pergunta"), llm


def exhausted():
    counter = TokenCounter(limit=10, ratio=0.9)
    counter.add(9)
    return counter


def test_high_score_answers_with_the_citation_built_by_code():
    state, _ = run(
        classified(), answered("faq-geral#s2", "faq-geral#s1", "faq-geral#s2"),
        chunks=[chunk(0.8), chunk(0.6, 2)],
    )
    assert state["resposta"] == (
        f"{messages.ASSISTANT_PREFIX} Resposta.\n\n"
        "Fonte: faq-geral › Título 2?; faq-geral › Título 1?"
    )
    assert state["status"] == "ativo"


def test_between_thresholds_answers_and_offers_a_person():
    state, _ = run(classified(), answered("faq-geral#s1"), chunks=[chunk(0.5)])
    assert state["resposta"].endswith(f"Fonte: faq-geral › Título 1?\n\n{messages.PARTIAL_OFFER}")
    assert state["status"] == "ativo"


def test_below_the_low_threshold_never_calls_the_responder():
    state, llm = run(classified(), chunks=[chunk(0.49)])
    assert state["resposta"].endswith(messages.LOW_CONFIDENCE)
    assert (state["status"], state["prioridade"]) == ("transbordado", "normal")
    assert len(llm.calls) == 1  # the classifier only


def test_score_is_not_sent_to_the_model():
    _, llm = run(classified(), answered("faq-geral#s1"), chunks=[chunk(0.9)])
    assert "score" not in llm.calls[1][-1]["content"]


def test_source_that_was_not_retrieved_blocks_the_reply():
    state, _ = run(classified(), answered("faq-geral#s1", "faq-geral#s9"), chunks=[chunk(0.9)])
    assert state["resposta"].endswith(messages.LOW_CONFIDENCE)
    assert "Resposta." not in state["resposta"]


def test_responder_failure_hands_off():
    state, _ = run(classified(), LLMTimeout("t"), chunks=[chunk(0.9)])
    assert state["resposta"].endswith(messages.FAILURE)


def test_out_of_quota_sends_the_literal_passage_when_the_score_is_high():
    state, llm = run(chunks=[chunk(0.8), chunk(0.7, 2)], counter=exhausted())
    assert state["resposta"] == f"{messages.ASSISTANT_PREFIX} {literal_reply(chunk(0.8))}"
    assert state["status"] == "ativo"
    assert llm.calls == []


def test_quota_ending_before_the_responder_also_sends_the_passage():
    state, _ = run(classified(), LLMQuotaExhausted("q"), chunks=[chunk(0.9)])
    assert state["resposta"].endswith(literal_reply(chunk(0.9)))


@pytest.mark.parametrize("score", [0.79, 0.3])
def test_out_of_quota_and_not_high_hands_off(score):
    state, _ = run(chunks=[chunk(score)], counter=exhausted())
    assert state["resposta"].endswith(messages.FAILURE)
    assert state["status"] == "transbordado"


def test_out_of_quota_never_answers_over_a_trigger():
    state, _ = run(chunks=[chunk(0.9)], counter=exhausted(), strong=["prazo"])
    assert state["resposta"].endswith(messages.DEADLINE)


# --- every passage of the base must get through the output guard


@pytest.mark.parametrize("section", SECTIONS, ids=lambda s: s.id)
def test_every_passage_passes_the_output_guard(section):
    passage = Chunk(id=section.id, titulo=section.titulo, texto=section.texto)
    assert check_output(literal_reply(passage)) == []


# --- real model (skipped when it is not downloaded)


@pytest.fixture(scope="module")
def real_retriever():
    return Retriever(OnnxEmbedder())


@needs_model
def test_real_tokenizer_keeps_the_reference_ids():
    """Ids produced by the original tokenizer.json for the same text (2026-12-10)."""
    tokenizer = XlmRobertaTokenizer(model.MODEL_DIR / "sentencepiece.bpe.model")
    assert tokenizer.encode("query: qal o horrario de atendimeto?? 😅🙏 vcs abrem amnh") == [
        0, 41, 1294, 12, 16513, 36, 3328, 42, 6723, 8, 95386, 282, 188, 4767, 6, 239569,
        113612, 81, 4439, 10, 135147, 444, 6457, 2,
    ]


@needs_model
def test_c01_retrieves_the_opening_hours(real_retriever):
    found = real_retriever("Qual é o horário de atendimento de vocês?", "indefinida")
    assert found[0].id == "faq-geral#qual-e-o-horario-de-atendimento"


@needs_model
def test_thresholds_hold_on_the_calibration_set(real_retriever):
    """Every answerable question clears the low one; no unanswerable one the high one."""
    cases = json.loads((ROOT / "evals" / "rag_calibracao.json").read_text(encoding="utf-8"))
    settings = Settings()
    for case in cases["respondiveis"]:
        assert real_retriever(case["pergunta"], "indefinida")[0].score >= settings.rag_low, case
    for case in cases["nao_respondiveis"]:
        assert real_retriever(case["pergunta"], "indefinida")[0].score < settings.rag_high, case


@needs_model
def test_c18_is_handed_off_when_the_passages_do_not_answer(real_retriever):
    """c18 scores in the middle band: the hand-off relies on `suportada=false`."""
    unsupported = {"resposta": "", "fontes": [], "suportada": False}
    llm = FakeLLMClient([classified(), unsupported])
    state = Agent(Deps(llm=llm, retriever=real_retriever)).chat(
        "c18", "Oi, vocês têm estacionamento para quem vai na consulta?"
    )
    assert state["resposta"].endswith(messages.LOW_CONFIDENCE)
    assert state["status"] == "transbordado"
    assert len(llm.calls) == 2


@needs_model
def test_real_model_accepts_a_message_over_the_token_limit(real_retriever):
    assert len(real_retriever("audiência amanhã " * 1000, "indefinida")) == 3


@needs_model
def test_real_index_matches_the_real_model():
    stored = np.load(INDEX_DIR / "vectors.npy")[0]
    section = SECTIONS[0]
    fresh = OnnxEmbedder().embed_passages([f"{section.titulo}\n{section.texto}"])[0]
    assert float(stored @ fresh) > 0.99
