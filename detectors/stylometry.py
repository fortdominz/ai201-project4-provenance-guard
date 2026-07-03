"""Signal 2 (structural/statistical): stylometric heuristics.

Pure Python, no LLM. We measure the *shape* of the writing, not its meaning. The
core insight: AI prose tends to be uniform (even sentence lengths, medium-long,
steady vocabulary), while human writing is bursty -- it mixes very short and very
long sentences and varies its rhythm.

Metrics used:
  - sentence-length coefficient of variation (CV = std / mean)  -> burstiness
  - type-token ratio (TTR)                                      -> vocab diversity
  - mean sentence length (in words)

Blind spot: very short texts have too few sentences to measure burstiness, and
naturally uniform human writing (a simple list, a children's rhyme, terse
instructions) can look "AI-uniform". This signal returns a soft 0.5 when it does
not have enough text to be trustworthy.
"""
import re
import statistics

_SENTENCE_SPLIT = re.compile(r"[.!?]+")
_WORD = re.compile(r"[A-Za-z']+")


def _sentences(text: str):
    return [s.strip() for s in _SENTENCE_SPLIT.split(text) if s.strip()]


def analyze_stylometry(text: str) -> dict:
    sentences = _sentences(text)
    words = _WORD.findall(text.lower())
    n_tokens = len(words)

    metrics = {
        "n_sentences": len(sentences),
        "n_tokens": n_tokens,
        "sentence_len_cv": None,
        "type_token_ratio": None,
        "mean_sentence_len": None,
    }

    # Not enough text to judge structure -> stay neutral, say so.
    if len(sentences) < 3 or n_tokens < 25:
        return {
            "signal": "stylometry",
            "score": 0.5,
            "metrics": metrics,
            "note": "too little text for a reliable structural read; neutral 0.5",
        }

    lengths = [len(_WORD.findall(s)) for s in sentences]
    lengths = [n for n in lengths if n > 0]
    mean_len = statistics.mean(lengths)
    std_len = statistics.pstdev(lengths)
    cv = std_len / mean_len if mean_len else 0.0

    # TTR over a capped window so length doesn't distort it.
    window = words[:200]
    ttr = len(set(window)) / len(window)

    metrics.update(
        sentence_len_cv=round(cv, 3),
        type_token_ratio=round(ttr, 3),
        mean_sentence_len=round(mean_len, 2),
    )

    # Transparent, additive scoring. Start neutral and nudge with explicit
    # amounts so every point of the score is explainable.
    score = 0.5

    # 1. Burstiness (strongest structural tell).
    if cv < 0.30:
        score += 0.20            # very uniform -> AI-like
    elif cv < 0.45:
        score += 0.10
    elif cv > 0.75:
        score -= 0.20            # very bursty -> human-like
    elif cv > 0.60:
        score -= 0.10

    # 2. Vocabulary diversity.
    if ttr > 0.72:
        score += 0.08            # relentlessly varied -> AI polish
    elif ttr < 0.45:
        score -= 0.08            # repetitive simple words -> casual human

    # 3. Mean sentence length (AI trends medium-long and even).
    if mean_len >= 22:
        score += 0.06
    elif mean_len <= 10:
        score -= 0.06

    score = min(0.95, max(0.05, score))

    return {"signal": "stylometry", "score": round(score, 3), "metrics": metrics}
