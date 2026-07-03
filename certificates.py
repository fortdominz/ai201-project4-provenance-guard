"""Provenance certificate: a "verified human creator" credential.  [stretch]

Flow:
  1. POST /verify/request  -> we issue a CHALLENGE: write a few original
     sentences and include a random required word (proves a live, deliberate act,
     and the word stops someone from pasting old text).
  2. POST /verify/submit   -> the creator sends the challenge_id + their response.
     We check the required word is present AND run the detection pipeline on the
     response; if it reads human enough, we issue a signed-ish certificate.
  3. The certificate is stored and, on any future /submit by that creator, a
     "✅ Verified Human Creator" badge is attached to the response and label.

This is a lightweight proof-of-concept for the workflow, not real-world identity
verification -- see "Known limitations" in the README.
"""
import uuid
import random
from datetime import datetime, timezone, timedelta

import db
from config import CERT_VALIDITY_DAYS

_CHALLENGE_WORDS = ["lantern", "cascade", "meridian", "thistle", "harbor",
                    "ember", "quartz", "willow", "cobalt", "marrow"]

# A response that itself scores at or above this p_ai is rejected -- we won't
# hand a "verified human" badge to text that looks AI-written.
_MAX_AI_FOR_VERIFY = 0.60


def new_challenge(creator_id: str) -> dict:
    challenge_id = uuid.uuid4().hex[:12]
    phrase = random.choice(_CHALLENGE_WORDS)
    db.save_challenge(challenge_id, creator_id, phrase, db.now_iso())
    return {
        "challenge_id": challenge_id,
        "creator_id": creator_id,
        "required_word": phrase,
        "instructions": (
            f"To earn a Verified Human Creator badge, write 3-5 original "
            f"sentences about why you make what you make, and include the word "
            f"'{phrase}' somewhere natural. Send it to POST /verify/submit with "
            f"this challenge_id."
        ),
    }


def review_verification(challenge_id: str, response_text: str,
                        response_p_ai: float) -> dict:
    ch = db.get_challenge(challenge_id)
    if not ch:
        return {"verified": False, "reason": "unknown or expired challenge"}
    if ch["used"]:
        return {"verified": False, "reason": "challenge already used"}
    if ch["phrase"].lower() not in (response_text or "").lower():
        return {"verified": False,
                "reason": f"required word '{ch['phrase']}' not found in response"}
    if response_p_ai >= _MAX_AI_FOR_VERIFY:
        return {"verified": False,
                "reason": "the submitted verification text itself scored as "
                          "likely AI-generated"}

    cert_id = "PGV-" + uuid.uuid4().hex[:16].upper()
    issued = datetime.now(timezone.utc)
    expires = issued + timedelta(days=CERT_VALIDITY_DAYS)
    db.mark_challenge_used(challenge_id)
    db.save_certificate(cert_id, ch["creator_id"], challenge_id,
                        issued.isoformat(), expires.isoformat())
    return {
        "verified": True,
        "certificate": {
            "cert_id": cert_id,
            "creator_id": ch["creator_id"],
            "issued_at": issued.isoformat(),
            "expires_at": expires.isoformat(),
            "badge": "✅ Verified Human Creator",
        },
    }
