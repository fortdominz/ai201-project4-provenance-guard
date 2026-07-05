"""Signal 3 (lexical fingerprint): word-choice tells.  [ensemble stretch]

Distinct from stylometry: stylometry looks at the statistical SHAPE of the text;
this looks at specific VOCABULARY and formatting fingerprints. Certain phrases
and artifacts are strongly associated with LLM output, while other markers are
strongly human/casual.

  AI-leaning tells   : "moreover", "furthermore", "it is important to note",
                       "delve", "tapestry", "underscore", "navigating the",
                       "in the realm of", "a testament to", em-dash density.
  Human-leaning tells: contractions/slang ("lol", "tbh", "kinda", "gonna"),
                       standalone lowercase "i", "...", multiple "!!".

Blind spot: it is a keyword counter. A human who happens to write "moreover" and
"furthermore" gets nudged toward AI; an AI told to "write casually with slang"
gets nudged toward human. That is why it is the lowest-weighted signal.
"""
import re

_AI_PHRASES = [
    "moreover", "furthermore", "in conclusion", "it is important to note",
    "it's worth noting", "it is worth noting", "delve", "tapestry", "underscore",
    "navigating the", "in the realm of", "a testament to", "plays a crucial role",
    "plays a vital role", "when it comes to", "on the other hand", "firstly",
    "secondly", "in today's world", "ever-evolving", "seamless", "robust",
]
_HUMAN_MARKERS = [
    "lol", "lmao", "tbh", "idk", "kinda", "gonna", "wanna", "honestly", "nah",
    "yeah", "ugh", "omg", "btw", "sorta", "gotta",
]

_WORD = re.compile(r"[A-Za-z']+")
_LONE_I = re.compile(r"(?<![\w'])i(?![\w'])")   # standalone lowercase "i"


def analyze_lexical(text: str) -> dict:
    lower = text.lower()
    n_words = max(len(_WORD.findall(text)), 1)
    per_100 = 100.0 / n_words

    ai_hits = sum(lower.count(p) for p in _AI_PHRASES)
    human_hits = sum(len(re.findall(rf"(?<!\w){re.escape(m)}(?!\w)", lower))
                     for m in _HUMAN_MARKERS)
    em_dashes = text.count("—")               # "—"
    lone_i = len(_LONE_I.findall(text))            # lowercase "i" as a pronoun
    bangs = text.count("!")
    ellipses = text.count("...")

    metrics = {
        "ai_phrase_hits": ai_hits,
        "human_marker_hits": human_hits,
        "em_dashes": em_dashes,
        "lone_lowercase_i": lone_i,
        "exclamations": bangs,
        "ellipses": ellipses,
    }

    score = 0.5
    # AI-leaning nudges (normalized so long texts aren't unfairly penalized).
    score += min(0.30, ai_hits * per_100 * 0.12)
    score += min(0.10, em_dashes * per_100 * 0.10)
    # Human-leaning nudges.
    score -= min(0.30, human_hits * per_100 * 0.15)
    score -= min(0.12, lone_i * per_100 * 0.10)
    score -= min(0.06, ellipses * per_100 * 0.08)
    if bangs >= 3:
        score -= 0.05

    score = min(0.95, max(0.05, score))
    return {"signal": "lexical", "score": round(score, 3), "metrics": metrics}


def analyze_lexical_sentences(sentences: list) -> dict:
    """Score each sentence's word-choice individually, then average. Also reports
    the whole-text metric counts (for the audit view)."""
    if not sentences:
        return {"signal": "lexical", "score": 0.5, "per_sentence": [], "metrics": {}}
    per = [analyze_lexical(s)["score"] for s in sentences]
    avg = sum(per) / len(per)
    whole_metrics = analyze_lexical(" ".join(sentences))["metrics"]
    return {
        "signal": "lexical",
        "score": round(avg, 3),
        "per_sentence": [round(s, 3) for s in per],
        "metrics": whole_metrics,
    }
