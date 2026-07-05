"""Provenance Guard -- Flask API.

Endpoints
  POST /submit                      classify content, return verdict + label
  POST /appeal                      contest a classification -> status under_review
  GET  /log                         recent structured audit entries
  POST /verify/request              start human-verification (stretch)
  POST /verify/submit               finish verification, earn a certificate (stretch)
  GET  /creator/<id>/certificate    check a creator's certificate (stretch)
  GET  /analytics                   detection/appeal metrics as JSON (stretch)
  GET  /dashboard                   HTML analytics dashboard (stretch)
  GET  /                            health + endpoint index
"""
import uuid

from flask import Flask, request, jsonify, render_template
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

import db
import audit
import certificates
import pipeline
from config import (
    SUBMIT_RATE_LIMITS, APPEAL_RATE_LIMITS, RATE_LIMIT_STORAGE, MAX_WORD_COUNT,
)

app = Flask(__name__)
db.init_db()

limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=[],
    storage_uri=RATE_LIMIT_STORAGE,
)


# --- helpers -----------------------------------------------------------------
def _json_body():
    return request.get_json(force=True, silent=True) or {}


# --- required: submission ----------------------------------------------------
@app.route("/submit", methods=["POST"])
@limiter.limit(SUBMIT_RATE_LIMITS)
def submit():
    body = _json_body()
    creator_id = body.get("creator_id")
    text = (body.get("text") or "").strip()
    content_type = body.get("content_type", "text")
    metadata = body.get("metadata")

    if not creator_id:
        return jsonify({"error": "creator_id is required"}), 400
    if content_type == "text" and not text:
        return jsonify({"error": "text is required for content_type 'text'"}), 400
    if content_type == "image_metadata" and not metadata and not text:
        return jsonify({"error": "image_metadata submissions need 'metadata' "
                                 "and/or a 'text' description"}), 400

    word_count = len(text.split())
    if word_count > MAX_WORD_COUNT:
        return jsonify({
            "error": f"content exceeds the {MAX_WORD_COUNT}-word limit "
                     f"({word_count} words submitted)",
            "hint": "Submit a shorter excerpt; this service is tuned for short "
                    "creative pieces.",
            "word_count": word_count,
            "max_words": MAX_WORD_COUNT,
        }), 400

    result = pipeline.analyze(text, content_type=content_type, metadata=metadata)

    content_id = uuid.uuid4().hex
    cert = db.get_active_certificate(creator_id)  # verified human creator?

    record = {
        "content_id": content_id,
        "creator_id": creator_id,
        "content_type": content_type,
        "text": text[:8000],
        "timestamp": db.now_iso(),
        "created_at": db.now_iso(),
        "attribution": result["attribution"],
        "ai_probability": result["ai_probability"],
        "confidence": result["confidence"],
        "spread": result["spread"],
        "signal_scores": result["signal_scores"],
        "n_sentences": result["n_sentences"],
        "status": "classified",
        "verified_human": bool(cert),
    }
    db.save_content(record)
    audit.log_submission(record)

    response = {
        "content_id": content_id,
        "creator_id": creator_id,
        "content_type": content_type,
        "attribution": result["attribution"],
        "confidence": result["confidence"],
        "ai_probability": result["ai_probability"],
        "signals": result["signals"],
        "signal_scores": result["signal_scores"],
        "weights_used": result["weights_used"],
        "n_sentences": result["n_sentences"],
        "per_sentence": result["per_sentence"],
        "label": result["label"],
        "status": "classified",
    }
    if cert:
        response["provenance"] = {
            "verified_human_creator": True,
            "badge": "✅ Verified Human Creator",
            "cert_id": cert["cert_id"],
            "note": "This creator has completed human verification.",
        }
    return jsonify(response), 200


# --- required: appeals -------------------------------------------------------
@app.route("/appeal", methods=["POST"])
@limiter.limit(APPEAL_RATE_LIMITS)
def appeal():
    body = _json_body()
    content_id = body.get("content_id")
    reasoning = (body.get("creator_reasoning") or "").strip()

    if not content_id or not reasoning:
        return jsonify({"error": "content_id and creator_reasoning are required"}), 400

    content = db.get_content(content_id)
    if not content:
        return jsonify({"error": f"no content found with id {content_id}"}), 404

    db.update_status(content_id, "under_review")
    db.add_appeal(content_id, content["creator_id"], reasoning,
                  content["attribution"], content["confidence"])

    appeal_record = {
        "content_id": content_id,
        "creator_id": content["creator_id"],
        "timestamp": db.now_iso(),
        "original_attribution": content["attribution"],
        "original_confidence": content["confidence"],
        "appeal_reasoning": reasoning,
        "status": "under_review",
    }
    audit.log_appeal(appeal_record)

    return jsonify({
        "message": "Appeal received. This content is now under human review.",
        "content_id": content_id,
        "status": "under_review",
        "original_decision": {
            "attribution": content["attribution"],
            "confidence": content["confidence"],
        },
    }), 200


# --- required: audit log -----------------------------------------------------
@app.route("/log", methods=["GET"])
def log():
    limit = request.args.get("limit", default=50, type=int)
    return jsonify({"entries": audit.recent(limit)}), 200


# --- stretch: provenance certificate -----------------------------------------
@app.route("/verify/request", methods=["POST"])
def verify_request():
    body = _json_body()
    creator_id = body.get("creator_id")
    if not creator_id:
        return jsonify({"error": "creator_id is required"}), 400
    return jsonify(certificates.new_challenge(creator_id)), 200


@app.route("/verify/submit", methods=["POST"])
def verify_submit():
    body = _json_body()
    challenge_id = body.get("challenge_id")
    response_text = (body.get("response_text") or "").strip()
    if not challenge_id or not response_text:
        return jsonify({"error": "challenge_id and response_text are required"}), 400

    # Run detection on the verification text itself; it must read human enough.
    detection = pipeline.analyze(response_text)
    outcome = certificates.review_verification(
        challenge_id, response_text, detection["ai_probability"]
    )

    ch = db.get_challenge(challenge_id)
    audit.log_verification({
        "creator_id": ch["creator_id"] if ch else "unknown",
        "timestamp": db.now_iso(),
        "verified": outcome["verified"],
        "detection_p_ai": detection["ai_probability"],
        "detail": outcome,
    })
    status = 200 if outcome["verified"] else 422
    return jsonify(outcome), status


@app.route("/creator/<creator_id>/certificate", methods=["GET"])
def creator_certificate(creator_id):
    cert = db.get_active_certificate(creator_id)
    if not cert:
        return jsonify({"creator_id": creator_id, "verified_human": False}), 200
    return jsonify({
        "creator_id": creator_id,
        "verified_human": True,
        "badge": "✅ Verified Human Creator",
        "certificate": cert,
    }), 200


# --- stretch: analytics ------------------------------------------------------
@app.route("/analytics", methods=["GET"])
def analytics():
    return jsonify(db.analytics_summary()), 200


@app.route("/dashboard", methods=["GET"])
def dashboard():
    return render_template("dashboard.html")


@app.route("/try", methods=["GET"])
def try_page():
    # A tiny browser UI over POST /submit: paste text, see the verdict + label +
    # per-sentence breakdown. For demos/convenience; the API is the real product.
    return render_template("try.html")


# --- index -------------------------------------------------------------------
@app.route("/", methods=["GET"])
def index():
    return jsonify({
        "service": "Provenance Guard",
        "status": "ok",
        "endpoints": {
            "POST /submit": "classify content (text or image_metadata)",
            "POST /appeal": "contest a classification",
            "GET /log": "recent audit entries",
            "POST /verify/request": "start human verification (stretch)",
            "POST /verify/submit": "complete verification (stretch)",
            "GET /creator/<id>/certificate": "certificate status (stretch)",
            "GET /analytics": "detection metrics (stretch)",
            "GET /dashboard": "analytics dashboard (stretch)",
            "GET /try": "browser tester — paste text, see the verdict",
        },
    }), 200


@app.errorhandler(429)
def ratelimit_handler(e):
    return jsonify({
        "error": "rate limit exceeded",
        "detail": str(e.description),
        "hint": "This endpoint is throttled to prevent flooding. Try again shortly.",
    }), 429


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
