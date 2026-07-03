"""SQLite persistence for Provenance Guard.

One small relational store backs the whole system:
  - content       : every submission + its classification and current status
  - audit         : append-only structured log of every decision and event
  - appeals       : creator appeals, joined to their original decision
  - challenges    : verification challenges issued to creators (stretch)
  - certificates  : "verified human" credentials that were earned (stretch)

We open a fresh connection per call (check_same_thread off) so the Flask dev
server's threads never share a cursor. The DB is tiny, so this is plenty fast.
"""
import os
import json
import sqlite3
from datetime import datetime, timezone

from config import DB_PATH


def _connect():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def init_db():
    conn = _connect()
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS content (
            content_id     TEXT PRIMARY KEY,
            creator_id     TEXT NOT NULL,
            content_type   TEXT NOT NULL DEFAULT 'text',
            text           TEXT,
            attribution    TEXT,
            ai_probability REAL,
            confidence     REAL,
            spread         REAL,
            signals_json   TEXT,
            status         TEXT DEFAULT 'classified',
            verified_human INTEGER DEFAULT 0,
            created_at     TEXT
        );

        CREATE TABLE IF NOT EXISTS audit (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            event        TEXT,
            content_id   TEXT,
            creator_id   TEXT,
            timestamp    TEXT,
            payload_json TEXT
        );

        CREATE TABLE IF NOT EXISTS appeals (
            id                   INTEGER PRIMARY KEY AUTOINCREMENT,
            content_id           TEXT,
            creator_id           TEXT,
            creator_reasoning    TEXT,
            original_attribution TEXT,
            original_confidence  REAL,
            status               TEXT,
            created_at           TEXT
        );

        CREATE TABLE IF NOT EXISTS challenges (
            challenge_id TEXT PRIMARY KEY,
            creator_id   TEXT,
            phrase       TEXT,
            created_at   TEXT,
            used         INTEGER DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS certificates (
            cert_id      TEXT PRIMARY KEY,
            creator_id   TEXT,
            challenge_id TEXT,
            issued_at    TEXT,
            expires_at   TEXT,
            status       TEXT DEFAULT 'active'
        );
        """
    )
    conn.commit()
    conn.close()


# --- content -----------------------------------------------------------------
def save_content(record: dict):
    conn = _connect()
    conn.execute(
        """INSERT INTO content
           (content_id, creator_id, content_type, text, attribution,
            ai_probability, confidence, spread, signals_json, status,
            verified_human, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            record["content_id"],
            record["creator_id"],
            record.get("content_type", "text"),
            record.get("text", ""),
            record["attribution"],
            record["ai_probability"],
            record["confidence"],
            record.get("spread"),
            json.dumps(record.get("signal_scores", {})),
            record.get("status", "classified"),
            1 if record.get("verified_human") else 0,
            record["created_at"],
        ),
    )
    conn.commit()
    conn.close()


def get_content(content_id: str):
    conn = _connect()
    row = conn.execute(
        "SELECT * FROM content WHERE content_id = ?", (content_id,)
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def update_status(content_id: str, status: str) -> bool:
    conn = _connect()
    cur = conn.execute(
        "UPDATE content SET status = ? WHERE content_id = ?", (status, content_id)
    )
    conn.commit()
    changed = cur.rowcount > 0
    conn.close()
    return changed


# --- audit -------------------------------------------------------------------
def add_audit(event: str, content_id: str, creator_id: str, payload: dict):
    conn = _connect()
    conn.execute(
        """INSERT INTO audit (event, content_id, creator_id, timestamp, payload_json)
           VALUES (?,?,?,?,?)""",
        (event, content_id, creator_id, payload.get("timestamp", now_iso()),
         json.dumps(payload)),
    )
    conn.commit()
    conn.close()


def get_audit(limit: int = 50):
    conn = _connect()
    rows = conn.execute(
        "SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    entries = []
    for r in rows:
        payload = json.loads(r["payload_json"])
        payload.setdefault("event", r["event"])
        entries.append(payload)
    return entries


# --- appeals -----------------------------------------------------------------
def add_appeal(content_id, creator_id, reasoning, original_attribution,
               original_confidence):
    conn = _connect()
    conn.execute(
        """INSERT INTO appeals
           (content_id, creator_id, creator_reasoning, original_attribution,
            original_confidence, status, created_at)
           VALUES (?,?,?,?,?,?,?)""",
        (content_id, creator_id, reasoning, original_attribution,
         original_confidence, "under_review", now_iso()),
    )
    conn.commit()
    conn.close()


# --- challenges & certificates (stretch: provenance certificate) -------------
def save_challenge(challenge_id, creator_id, phrase, created_at):
    conn = _connect()
    conn.execute(
        "INSERT INTO challenges (challenge_id, creator_id, phrase, created_at, used) "
        "VALUES (?,?,?,?,0)",
        (challenge_id, creator_id, phrase, created_at),
    )
    conn.commit()
    conn.close()


def get_challenge(challenge_id):
    conn = _connect()
    row = conn.execute(
        "SELECT * FROM challenges WHERE challenge_id = ?", (challenge_id,)
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def mark_challenge_used(challenge_id):
    conn = _connect()
    conn.execute("UPDATE challenges SET used = 1 WHERE challenge_id = ?", (challenge_id,))
    conn.commit()
    conn.close()


def save_certificate(cert_id, creator_id, challenge_id, issued_at, expires_at):
    conn = _connect()
    conn.execute(
        """INSERT INTO certificates
           (cert_id, creator_id, challenge_id, issued_at, expires_at, status)
           VALUES (?,?,?,?,?, 'active')""",
        (cert_id, creator_id, challenge_id, issued_at, expires_at),
    )
    conn.commit()
    conn.close()


def get_active_certificate(creator_id):
    """Return the newest active, non-expired certificate for a creator, or None."""
    conn = _connect()
    row = conn.execute(
        "SELECT * FROM certificates WHERE creator_id = ? AND status = 'active' "
        "ORDER BY issued_at DESC LIMIT 1",
        (creator_id,),
    ).fetchone()
    conn.close()
    if not row:
        return None
    cert = dict(row)
    if cert["expires_at"] < now_iso():
        return None
    return cert


# --- analytics (stretch: dashboard) ------------------------------------------
def analytics_summary():
    conn = _connect()
    total = conn.execute("SELECT COUNT(*) FROM content").fetchone()[0]
    distribution = {
        row["attribution"]: row["n"]
        for row in conn.execute(
            "SELECT attribution, COUNT(*) AS n FROM content GROUP BY attribution"
        )
    }
    appeals = conn.execute("SELECT COUNT(*) FROM appeals").fetchone()[0]
    under_review = conn.execute(
        "SELECT COUNT(*) FROM content WHERE status = 'under_review'"
    ).fetchone()[0]
    avg_conf = conn.execute("SELECT AVG(confidence) FROM content").fetchone()[0]
    avg_pai = conn.execute("SELECT AVG(ai_probability) FROM content").fetchone()[0]
    avg_spread = conn.execute("SELECT AVG(spread) FROM content").fetchone()[0]
    verified = conn.execute(
        "SELECT COUNT(*) FROM certificates WHERE status = 'active'"
    ).fetchone()[0]
    conn.close()
    return {
        "total_submissions": total,
        "attribution_distribution": distribution,
        "appeals_filed": appeals,
        "appeal_rate": round(appeals / total, 3) if total else 0.0,
        "under_review": under_review,
        "avg_confidence": round(avg_conf, 3) if avg_conf is not None else None,
        "avg_ai_probability": round(avg_pai, 3) if avg_pai is not None else None,
        "avg_signal_spread": round(avg_spread, 3) if avg_spread is not None else None,
        "verified_creators": verified,
    }
