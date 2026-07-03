"""Confidence scoring: turn several signal scores into one honest verdict.

Design decisions (the interesting part of the project):

1. Each signal reports p_ai in [0,1]. We combine them with a WEIGHTED MEAN
   (weights in config.py) into a single p_ai.

2. We compute the SPREAD between signals. Spread is our uncertainty detector:
   if the signals strongly disagree, the average is meaningless and we return
   "uncertain" no matter what -- rather than splitting the difference and
   pretending we know.

3. Attribution uses an ASYMMETRIC band (AI needs >= 0.70, human needs <= 0.40).
   The wide middle protects human creators from false accusations.

4. `confidence` = how sure we are of the verdict, in [0,1]. It is
       directional_strength * agreement
   where directional_strength = |p_ai - 0.5| * 2 (0 at the fence, 1 at extremes)
   and agreement = 1 - spread. This makes the confidence number self-consistent:
   an "uncertain" result automatically gets a low confidence, because either the
   probability sat near 0.5 OR the signals disagreed.
"""
from config import (
    WEIGHTS, AI_THRESHOLD, HUMAN_THRESHOLD, DISAGREEMENT_THRESHOLD,
)


def combine(signal_scores: dict, weights: dict = None) -> dict:
    """signal_scores: {name: float in [0,1] or None}. Returns the verdict dict."""
    weights = weights or WEIGHTS
    present = {k: v for k, v in signal_scores.items() if v is not None}

    if not present:  # nothing to go on
        return {"attribution": "uncertain", "ai_probability": 0.5,
                "confidence": 0.0, "spread": 0.0, "agreement": 1.0,
                "weights_used": {}}

    # Weighted mean, renormalized over whichever signals are present.
    w = {k: weights.get(k, 0.0) for k in present}
    total_w = sum(w.values()) or 1.0
    p_ai = sum(present[k] * w[k] for k in present) / total_w

    vals = list(present.values())
    spread = (max(vals) - min(vals)) if len(vals) > 1 else 0.0
    agreement = 1.0 - spread

    # The disagreement -> "uncertain" rule only makes sense with a full ensemble
    # of 3+ independent signals. On the 2-signal image path the signals have very
    # different reliability (hard metadata vs. a soft caption read), so there we
    # trust the weighted mean rather than calling every mismatch "uncertain".
    strong_disagreement = len(vals) >= 3 and spread > DISAGREEMENT_THRESHOLD

    # Attribution.
    if strong_disagreement:
        attribution = "uncertain"          # signals conflict -> refuse to guess
    elif p_ai >= AI_THRESHOLD:
        attribution = "likely_ai"
    elif p_ai <= HUMAN_THRESHOLD:
        attribution = "likely_human"
    else:
        attribution = "uncertain"          # sits in the protective middle band

    directional = abs(p_ai - 0.5) * 2.0
    confidence = directional * agreement

    return {
        "attribution": attribution,
        "ai_probability": round(p_ai, 3),
        "confidence": round(confidence, 3),
        "spread": round(spread, 3),
        "agreement": round(agreement, 3),
        "weights_used": {k: round(w[k] / total_w, 3) for k in w},
    }
