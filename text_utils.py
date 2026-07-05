"""Shared text helpers.

`split_sentences` is used by the pipeline (to score sentences individually) and by
stylometry (to count sentences), so both agree on what "a sentence" is.

It is deliberately simple: split on sentence-ending punctuation followed by
whitespace. This over-splits on abbreviations ("Dr.", "e.g.") and decimals
("3.14") -- a documented limitation (see README) -- but it is fast, deterministic,
and dependency-free, which matters more than perfect segmentation for scoring.
"""
import re

_SPLIT = re.compile(r"(?<=[.!?])\s+")


def split_sentences(text: str) -> list:
    """Return a list of sentence strings (punctuation kept). Never returns []
    for non-empty input: text with no sentence punctuation is one 'sentence'."""
    text = (text or "").strip()
    if not text:
        return []
    parts = [p.strip() for p in _SPLIT.split(text) if p.strip()]
    return parts or [text]
