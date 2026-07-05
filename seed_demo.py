"""Seed the database with demo submissions + one appeal, and print a calibration
table. Doubles as the confidence-scoring validation (Milestone 4 evidence).

Run:  python seed_demo.py
Then: GET /log and GET /analytics will have real data to show.
"""
import uuid

import db
import audit
import pipeline

# (label, creator_id, text)  -- four inputs spanning the confidence range.
CASES = [
    ("CLEARLY AI", "demo-ai", (
        "Artificial intelligence represents a transformative paradigm shift in "
        "modern society. It is important to note that while the benefits of AI "
        "are numerous, it is equally essential to consider the ethical "
        "implications. Furthermore, stakeholders across various sectors must "
        "collaborate to ensure responsible deployment.")),
    ("CLEARLY HUMAN", "demo-human", (
        "ok so i finally tried that new ramen place downtown and honestly? "
        "underwhelming. the broth was fine but they put WAY too much sodium in "
        "it and i was thirsty for like three hours after. my friend got the "
        "spicy version and said it was better. probably won't go back unless "
        "someone drags me there")),
    ("BORDERLINE: formal human", "demo-formal", (
        "The relationship between monetary policy and asset price inflation has "
        "been extensively studied in the literature. Central banks face a "
        "fundamental tension between their mandate for price stability and the "
        "unintended consequences of prolonged low interest rates on equity and "
        "real estate valuations.")),
    ("BORDERLINE: edited AI", "demo-edited", (
        "I've been thinking a lot about remote work lately. There are genuine "
        "tradeoffs — flexibility and no commute on one side, isolation and "
        "blurred work-life boundaries on the other. Studies show productivity "
        "varies widely by individual and role type.")),
]


def run():
    db.init_db()
    print(f"\n{'CASE':<26}{'ATTRIBUTION':<16}{'p_ai':>6}{'conf':>7}"
          f"{'  [llm / stylo / lexical]'}")
    print("-" * 86)

    saved = []
    for label, creator_id, text in CASES:
        r = pipeline.analyze(text)
        content_id = uuid.uuid4().hex
        record = {
            "content_id": content_id, "creator_id": creator_id,
            "content_type": "text", "text": text[:2000],
            "timestamp": db.now_iso(), "created_at": db.now_iso(),
            "attribution": r["attribution"], "ai_probability": r["ai_probability"],
            "confidence": r["confidence"], "spread": r["spread"],
            "signal_scores": r["signal_scores"], "n_sentences": r["n_sentences"],
            "status": "classified", "verified_human": False,
        }
        db.save_content(record)
        audit.log_submission(record)
        saved.append((label, creator_id, content_id, r))

        s = r["signal_scores"]
        print(f"{label:<26}{r['attribution']:<16}{r['ai_probability']:>6}"
              f"{r['confidence']:>7}   "
              f"[{s['llm']} / {s['stylometry']} / {s['lexical']}]")

    # File an appeal on the formal-human case (the most likely false positive).
    for label, creator_id, content_id, r in saved:
        if creator_id == "demo-formal":
            db.update_status(content_id, "under_review")
            reasoning = ("I wrote this myself for an economics class. I am a "
                         "non-native English speaker and my academic style reads "
                         "more formal than casual writing.")
            db.add_appeal(content_id, creator_id, reasoning,
                          r["attribution"], r["confidence"])
            audit.log_appeal({
                "content_id": content_id, "creator_id": creator_id,
                "timestamp": db.now_iso(),
                "original_attribution": r["attribution"],
                "original_confidence": r["confidence"],
                "appeal_reasoning": reasoning, "status": "under_review",
            })
            print(f"\n[appeal filed on '{label}' -> {content_id}]")
            break

    print("\nDone. Try:  GET /log   and   GET /analytics\n")


if __name__ == "__main__":
    run()
