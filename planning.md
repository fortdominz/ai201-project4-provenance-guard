# Provenance Guard — Planning & Design Spec

A backend a creative-sharing platform can plug in to classify submitted content
(human vs. AI), score confidence honestly, show a transparency label, and let
creators appeal. This document is the spec I designed **before** implementation;
it drove the code and the AI prompts I used to generate it.

---

## 1. Detection signals

The pipeline uses **three independent signals** (two are required; the third is
the ensemble stretch). Each returns `p_ai` ∈ [0, 1] = its own estimate of the
probability the text is AI-generated.

| Signal | Kind | What it measures | Output |
|--------|------|------------------|--------|
| **1. LLM classifier (Groq)** | Semantic | Asks `llama-3.3-70b-versatile` to judge whether the text *reads* as AI: generic hedging, uniform rhythm, empty transitions, no personal stake. | float 0–1 + reasoning + tells |
| **2. Stylometry** | Structural / statistical | Pure-Python measurement of the text's *shape*: sentence-length coefficient of variation (burstiness), type-token ratio, mean sentence length. AI is uniform; humans are bursty. | float 0–1 + metrics |
| **3. Lexical fingerprint** | Vocabulary | Counts AI-favored phrases ("moreover", "it is important to note", "delve", em-dashes) vs. human/casual markers ("lol", "tbh", lowercase "i", "..."). | float 0–1 + metrics |

These are genuinely distinct: #1 is *judgment*, #2 is *arithmetic about structure*,
#3 is *arithmetic about word choice*. They fail in different ways, so combining
them is more informative than any one alone.

**Combination:** weighted mean, `WEIGHTS = {llm: 0.45, stylometry: 0.30, lexical: 0.25}`.
The LLM is the single most informative signal but the most foolable, so it is the
largest share *without* being a majority — the two deterministic signals (0.55
together) can out-vote it when they strongly agree.

**Sentence-level scoring:** a submission is split into sentences and each sentence is
scored, then averaged — because AI-vs-human is rarely uniform across a piece. The LLM
(one batched call returning a per-sentence array) and the lexical signal are averaged
across sentences; **stylometry stays document-level** because it measures variance
*across* sentences (a single sentence has nothing to vary). Submissions are capped at
**1000 words** so one request can't burn an unbounded number of Groq tokens. The
`/submit` response carries a per-sentence breakdown so the most AI-looking sentences
are visible.

**Blind spots (every signal has one):**
- **LLM** conflates "polished/formal" with "AI" → a skilled or non-native formal
  human writer can be over-flagged. (Mitigated by a high AI threshold + ensemble.)
- **Stylometry** flags any naturally uniform human writing (a simple list, a
  children's rhyme, terse instructions) as AI-like, and is unreliable on short text.
- **Lexical** is a keyword counter: a human who writes "moreover/furthermore" gets
  nudged toward AI; an AI told "write casually with slang" gets nudged toward human.
  (Lowest weight for this reason.)

---

## 2. Uncertainty representation

**What 0.5 means to a user:** "we genuinely don't know." Confidence is a design
decision first — I decided the *middle* must feel like an honest shrug, not a
coin-flip verdict, then built the math to produce that.

- Signals combine into `p_ai` (weighted mean).
- **Confidence** in the stated verdict = `directional_strength × agreement`, where
  `directional_strength = |p_ai − 0.5| × 2` (0 at the fence, 1 at the extremes) and
  `agreement = 1 − spread` (spread = max signal − min signal). This makes the number
  self-consistent: an "uncertain" result *automatically* gets low confidence, because
  either `p_ai` sat near 0.5 **or** the signals disagreed.

**Thresholds (deliberately asymmetric — the false-positive defense):**

| Condition | Verdict |
|-----------|---------|
| signals disagree by > 0.45 **(3-signal path only)** | `uncertain` |
| `p_ai ≥ 0.75` | `likely_ai` |
| `p_ai ≤ 0.35` | `likely_human` |
| otherwise (0.35–0.75) | `uncertain` |

The band is **asymmetric on purpose**: it takes strong evidence (≥ 0.75) to call
something AI, but only ≤ 0.35 to call it human. The wide 0.35–0.75 middle resolves
to "uncertain", which errs toward **not accusing a human** — the costliest error
on a writing platform.

---

## 3. Transparency label design

Three variants, one per verdict. Each embeds a plain-language band (High / Moderate
/ Low, cutoffs 0.66 / 0.40) plus the percentage, so 0.51 and 0.95 never read the same.

- **High-confidence AI (`likely_ai`):**
  > 🤖 Likely AI-generated · {band} confidence ({pct}%)
  > Our automated analysis found patterns consistent with AI-generated writing. This is an estimate from multiple independent signals, not a certainty. If you wrote this yourself, you can appeal and a human reviewer will take a look.

- **High-confidence human (`likely_human`):**
  > ✍️ Likely human-written · {band} confidence ({pct}%)
  > Content is {strength} to be human-written
  >
  > (`{strength}` = "highly likely" at ≥ 85% confidence, else "likely", so the
  > wording never overstates a low-confidence verdict.)

- **Uncertain (`uncertain`):**
  > ❓ Attribution uncertain · {band} confidence ({pct}%)
  > Our signals disagreed or were inconclusive, so we are NOT assigning an AI-or-human verdict. We would rather show this openly than risk mislabeling a real creator.

The AI variant is intentionally non-accusatory ("estimate", "not a certainty") and
always names the appeal path.

---

## 4. Appeals workflow

- **Who:** the creator of a classified piece (any submitter, keyed by `content_id`).
- **What they provide:** `content_id` + `creator_reasoning` (free text).
- **What the system does:** looks up the original decision, sets the content's
  `status → under_review`, records an appeal row joined to the original verdict, and
  writes an `appeal` entry to the audit log (original attribution + confidence +
  reasoning). No automated re-classification (not required).
- **What a reviewer sees** in the queue (via `GET /log`, filtered to appeals): the
  content_id, the creator's reasoning, and the original attribution/confidence side
  by side — everything needed to make a human call.

---

## 5. Anticipated edge cases (specific, not generic)

1. **Formal / academic or non-native human writing** (e.g., an economics paragraph).
   The LLM leans AI on tone and stylometry sees low burstiness → risk of a false
   positive. Our asymmetric band pushes these to **uncertain** rather than
   `likely_ai`, and the creator can appeal. *(Verified: our "formal human" test case
   lands at `uncertain`, confidence 0.08 — not accused.)*
2. **Very short or list-like text** (a haiku, a shopping list, a one-line caption).
   Too few sentences for stylometry to trust; it returns a soft 0.5 and says so,
   leaving the LLM to dominate — which is itself weak on tiny inputs. These should be
   treated as low-confidence / uncertain.
3. **Lightly edited AI** (AI draft a human tweaked). Signals split → lands
   `uncertain` by design, which is the honest answer.
4. **Human caption on an AI image** (multi-modal): caption reads human, metadata
   names an AI tool. Here the metadata is hard evidence and dominates (image path
   weights metadata 0.70), so it resolves to `likely_ai`.
5. **Citation-heavy / abbreviation-heavy text** ("Dr.", "e.g.", "3.14"). The crude
   sentence splitter breaks on `.?!` + whitespace, so these over-split into fragments
   scored as their own "sentences," skewing the per-sentence average. Acceptable for
   ordinary prose; a real deployment would use a proper sentence tokenizer.

---

## Architecture

```
                          ┌──────────────────────────────┐
   { text, creator_id } ─▶│  POST /submit                 │
                          │  [Flask-Limiter: 10/min;500/d]│──▶ 429 (rate) / 400 (>1000 words)
                          └───────────────┬───────────────┘
                                          │ assign content_id
                                          ▼
        ┌──────────────── DETECTION PIPELINE (pipeline.py) ────────────────┐
        │  text ─▶ split into sentences                                    │
        │   per-sentence ─▶ Signal 1 LLM (1 batched call) ─▶ avg   p_ai¹   │
        │   per-sentence ─▶ Signal 3 Lexical fingerprint  ─▶ avg   p_ai³   │
        │   whole doc    ─▶ Signal 2 Stylometry           ─▶       p_ai²   │
        └───────────────────────────┬─────────────────────────────────────┘
                                     │ three scores
                                     ▼
              CONFIDENCE SCORING (scoring.py):  weighted mean → p_ai
                 + spread/agreement → attribution + confidence
                                     │  {attribution, confidence}
                                     ▼
              TRANSPARENCY LABEL (labels.py):  verdict → plain-English text
                                     │  label + full record
                                     ▼
              AUDIT LOG (audit.py → db.py):  structured entry (SQLite)
                                     │
                                     ▼
     response { content_id, attribution, confidence, signals, label, per_sentence, [provenance] }


   APPEAL FLOW
   { content_id, creator_reasoning } ─▶ POST /appeal
        └▶ look up original decision ─▶ status → "under_review"
           ─▶ AUDIT LOG (appeal entry: original verdict + reasoning)
           ─▶ response { status: "under_review", original_decision }
```

**Narrative.** A submission enters `POST /submit`, clears the rate limiter and the
1000-word cap, and gets a `content_id`. The text is split into sentences; the LLM and
lexical signals score each sentence (and average), while stylometry reads the whole
document; scoring combines the three into one `p_ai`, a verdict, and a confidence; the
label layer turns that into reader-facing text; and the whole decision is written to
the audit log before the response returns. An appeal re-enters at `POST /appeal`, is
matched to its `content_id`, flips the content to `under_review`, and is logged
alongside the original decision.

---

## AI Tool Plan

Provenance Guard was scaffolded with AI assistance, spec-first. Plan per milestone:

- **M3 — submission endpoint + first signal.** Provide: §1 (detection signals) + the
  Architecture diagram. Ask for: the Flask skeleton with `POST /submit`, and
  `classify_llm()` (Signal 1). Verify: call the signal directly on 3 inputs and
  confirm it returns a 0–1 score matching the spec before wiring it into the route.
- **M4 — second signal + confidence scoring.** Provide: §1 + §2 (uncertainty) +
  diagram. Ask for: `analyze_stylometry()` and `scoring.combine()`. Verify: the
  scoring function must implement the *exact* thresholds in §2 (0.75 / 0.35 / 0.45
  disagreement) — check the generated code against them, and run 4 canonical inputs
  to confirm scores vary and match intuition.
- **M5 — production layer.** Provide: §3 (label variants) + §4 (appeals) + diagram.
  Ask for: `make_label()` and `POST /appeal`. Verify: render all three variants and
  diff against §3 text; confirm an appeal flips status to `under_review` and logs.

### Stretch (planned before building each)
- **Ensemble (3rd signal):** add `lexical.py` as a vocabulary-fingerprint signal;
  document the 0.45/0.30/0.25 weighting above.
- **Provenance certificate:** `/verify/request` issues a word-challenge;
  `/verify/submit` checks the word + runs detection on the response, then issues a
  "Verified Human Creator" credential displayed on future submissions.
- **Analytics dashboard:** `/analytics` (JSON) + `/dashboard` (HTML) showing the
  attribution distribution, appeal rate, and extra metrics (avg confidence, spread).
- **Multi-modal:** `content_type: "image_metadata"` path pairing the LLM (on the
  caption) with an image-metadata heuristic signal.
