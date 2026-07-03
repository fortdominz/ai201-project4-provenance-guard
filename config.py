"""Central configuration for Provenance Guard.

Every knob a reviewer might want to inspect lives here: the model, the scoring
thresholds, the ensemble weights, and the rate limits. Keeping them in one place
makes the design decisions auditable (and mirrors the pattern from the RepairSafe
lab in this course).
"""
import os
from dotenv import load_dotenv

# Resolve paths relative to THIS file, not the current working directory, so the
# app runs identically no matter where it is launched from.
_HERE = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(_HERE, ".env"))

# --- Groq / LLM ---------------------------------------------------------------
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
LLM_MODEL = "llama-3.3-70b-versatile"

# --- Storage ------------------------------------------------------------------
DB_PATH = os.getenv("PG_DB_PATH", os.path.join(_HERE, "data", "provenance.db"))

# --- Ensemble weights (text path; must sum to 1.0) ----------------------------
# Signal 1 (LLM) is the most informative but also the most foolable, so it gets
# the largest single share WITHOUT being a majority on its own. Signals 2 and 3
# are cheap, deterministic, and hard to game, so together (0.55) they can
# out-vote the LLM when they strongly agree.
WEIGHTS = {
    "llm": 0.45,
    "stylometry": 0.30,
    "lexical": 0.25,
}

# Weights for the image-metadata (multi-modal) path, which has no stylometry.
# The caption is only weak evidence about the IMAGE (anyone can write any
# caption), while the metadata is much harder provenance evidence, so metadata
# carries most of the weight here.
IMAGE_WEIGHTS = {
    "llm": 0.30,
    "metadata": 0.70,
}

# --- Classification thresholds ------------------------------------------------
# p_ai is the ensemble's estimated probability the content is AI-generated (0..1).
#
# The band is DELIBERATELY ASYMMETRIC. On a writing platform a false positive
# (calling a human's work AI) is worse than a false negative, so we demand
# stronger evidence to say "AI" (>= 0.70) than to say "human" (<= 0.40). The wide
# 0.40-0.70 middle resolves to "uncertain", which errs toward NOT accusing a human.
AI_THRESHOLD = 0.70       # p_ai must be >= this to be called "likely_ai"
HUMAN_THRESHOLD = 0.40    # p_ai must be <= this to be called "likely_human"

# If the individual signals disagree by more than this, we refuse to pick a side
# and return "uncertain" regardless of the average. This is honest uncertainty.
DISAGREEMENT_THRESHOLD = 0.45

# --- Confidence bands (plain-language wording for non-technical readers) -------
CONFIDENCE_HIGH = 0.66
CONFIDENCE_MODERATE = 0.40

# --- Rate limiting ------------------------------------------------------------
# Reasoning lives in the README. Short version: a real creator submits a handful
# of pieces a day, so 10/min + 100/day is generous for a human but throttles a
# script trying to probe or flood the classifier (each call costs a Groq request).
SUBMIT_RATE_LIMITS = "10 per minute;100 per day"
APPEAL_RATE_LIMITS = "5 per minute;50 per day"
RATE_LIMIT_STORAGE = "memory://"

# --- Provenance certificate (stretch) -----------------------------------------
CERT_VALIDITY_DAYS = 90
