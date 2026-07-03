"""The detection pipeline: text (or image metadata) -> verdict + label.

Shared by the Flask route and the demo-seed script so both run identical logic.
"""
from detectors.llm_signal import classify_llm
from detectors.stylometry import analyze_stylometry
from detectors.lexical import analyze_lexical
from detectors.metadata_signal import analyze_metadata
from scoring import combine
from labels import make_label
from config import IMAGE_WEIGHTS


def analyze(text: str, content_type: str = "text", metadata: dict = None) -> dict:
    """Run the appropriate signals, combine, and attach a transparency label."""
    if content_type == "image_metadata":
        # Multi-modal path: LLM over the caption + metadata heuristics.
        if text and text.strip():
            llm = classify_llm(text, content_kind="image caption/description")
        else:
            llm = {"signal": "llm", "score": None,
                   "reasoning": "no description provided", "ok": True}
        meta = analyze_metadata(metadata or {})
        signal_scores = {"llm": llm.get("score"), "metadata": meta["score"]}
        combo = combine(signal_scores, IMAGE_WEIGHTS)
        detail = {"llm": llm, "metadata": meta}
    else:
        # Text path: full 3-signal ensemble.
        llm = classify_llm(text)
        sty = analyze_stylometry(text)
        lex = analyze_lexical(text)
        signal_scores = {"llm": llm["score"], "stylometry": sty["score"],
                         "lexical": lex["score"]}
        combo = combine(signal_scores)
        detail = {"llm": llm, "stylometry": sty, "lexical": lex}

    label = make_label(combo["attribution"], combo["confidence"])
    return {
        **combo,
        "content_type": content_type,
        "signal_scores": signal_scores,
        "signals": detail,
        "label": label,
    }
