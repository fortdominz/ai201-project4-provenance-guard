"""The detection pipeline: text (or image metadata) -> verdict + label.

Shared by the Flask route and the demo-seed script so both run identical logic.

Text path (sentence-level scoring):
  1. Split the entry into sentences.
  2. Score each sentence individually with the two per-sentence signals -- the LLM
     (one batched call returning a score per sentence) and the lexical fingerprint --
     then AVERAGE each signal across the sentences.
  3. Stylometry stays DOCUMENT-level: it measures sentence-length variance *across*
     the piece, so a single sentence has nothing to vary. (See README.)
  4. Combine the three signal scores with the usual ensemble weights, then attach a
     transparency label. A per-sentence breakdown rides along in the response so a
     reader can see which sentences look most AI-like.
"""
from detectors.llm_signal import classify_llm, classify_llm_sentences
from detectors.stylometry import analyze_stylometry
from detectors.lexical import analyze_lexical, analyze_lexical_sentences
from detectors.metadata_signal import analyze_metadata
from scoring import combine
from labels import make_label
from text_utils import split_sentences
from config import IMAGE_WEIGHTS, WEIGHTS


def _sentence_breakdown(sentences, llm, lex):
    """Per-sentence view: each sentence with its LLM + lexical score and a combined
    per-sentence score (from just the two sentence-level signals, renormalized)."""
    llm_ps = llm.get("per_sentence") or []
    lex_ps = lex.get("per_sentence") or []
    w_llm, w_lex = WEIGHTS["llm"], WEIGHTS["lexical"]
    total = w_llm + w_lex
    rows = []
    for i, s in enumerate(sentences):
        l = llm_ps[i] if i < len(llm_ps) else None
        x = lex_ps[i] if i < len(lex_ps) else None
        combined = round((l * w_llm + x * w_lex) / total, 3) \
            if (l is not None and x is not None) else None
        rows.append({
            "sentence": s[:240],
            "llm": l,
            "lexical": x,
            "sentence_score": combined,
        })
    return rows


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
        per_sentence, n_sentences = [], 0
    else:
        # Text path: sentence-level scoring across a 3-signal ensemble.
        sentences = split_sentences(text)
        llm = classify_llm_sentences(sentences)      # per-sentence, averaged (1 call)
        lex = analyze_lexical_sentences(sentences)   # per-sentence, averaged
        sty = analyze_stylometry(text)               # document-level (needs whole text)
        signal_scores = {"llm": llm["score"], "stylometry": sty["score"],
                         "lexical": lex["score"]}
        combo = combine(signal_scores)
        detail = {"llm": llm, "stylometry": sty, "lexical": lex}
        per_sentence = _sentence_breakdown(sentences, llm, lex)
        n_sentences = len(sentences)

    label = make_label(combo["attribution"], combo["confidence"])
    return {
        **combo,
        "content_type": content_type,
        "signal_scores": signal_scores,
        "signals": detail,
        "label": label,
        "n_sentences": n_sentences,
        "per_sentence": per_sentence,
    }
