"""Transparency label: the plain-language notice a reader sees.

Three variants, one per attribution category. Each embeds a plain-language
confidence BAND (High / Moderate / Low) and the numeric percentage, so a 0.51
confidence and a 0.95 confidence never render the same words. The wording is
deliberately non-accusatory on the AI variant and always points to the appeal
path, because a false positive against a human is the costliest error here.
"""
from config import (
    CONFIDENCE_HIGH, CONFIDENCE_MODERATE, HUMAN_STRONG_LABEL_CONFIDENCE,
)


def confidence_band(confidence: float) -> str:
    if confidence >= CONFIDENCE_HIGH:
        return "High"
    if confidence >= CONFIDENCE_MODERATE:
        return "Moderate"
    return "Low"


LABELS = {
    "likely_ai": {
        "variant": "high-confidence AI",
        "headline": "🤖 Likely AI-generated",
        "template": (
            "🤖 Likely AI-generated · {band} confidence ({pct}%)\n"
            "Our automated analysis found patterns consistent with AI-generated "
            "writing. This is an estimate from multiple independent signals, not a "
            "certainty. If you wrote this yourself, you can appeal and a human "
            "reviewer will take a look."
        ),
    },
    "likely_human": {
        "variant": "high-confidence human",
        "headline": "✍️ Likely human-written",
        "template": (
            "✍️ Likely human-written · {band} confidence ({pct}%)\n"
            "Content is {strength} to be human-written"
        ),
    },
    "uncertain": {
        "variant": "uncertain",
        "headline": "❓ Attribution uncertain",
        "template": (
            "❓ Attribution uncertain · {band} confidence ({pct}%)\n"
            "Our signals disagreed or were inconclusive, so we are NOT assigning an "
            "AI-or-human verdict. We would rather show this openly than risk "
            "mislabeling a real creator."
        ),
    },
}


def make_label(attribution: str, confidence: float) -> dict:
    spec = LABELS[attribution]
    band = confidence_band(confidence)
    pct = round(confidence * 100)
    # Only claim "highly likely" once confidence clears the strong threshold;
    # otherwise the human label says a coherent "likely". (Other variants don't
    # reference {strength}, so passing it is harmless.)
    strength = "highly likely" if confidence >= HUMAN_STRONG_LABEL_CONFIDENCE else "likely"
    return {
        "variant": spec["variant"],
        "headline": spec["headline"],
        "confidence_band": band,
        "confidence_pct": pct,
        "display_text": spec["template"].format(band=band, pct=pct, strength=strength),
    }
