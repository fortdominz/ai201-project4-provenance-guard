"""Structured audit logging.

Every decision the system makes -- a classification, an appeal, a verification --
becomes one structured JSON record in the `audit` table (via db.add_audit). We
also print a one-line summary to the console so you can watch activity live, the
same convention used in the RepairSafe lab.
"""
import db


def log_submission(record: dict):
    db.add_audit("submission", record["content_id"], record["creator_id"], record)
    print(f"[AUDIT] submission {record['content_id'][:8]} "
          f"attribution={record['attribution']} "
          f"p_ai={record['ai_probability']} conf={record['confidence']}")


def log_appeal(record: dict):
    db.add_audit("appeal", record["content_id"], record["creator_id"], record)
    print(f"[AUDIT] appeal {record['content_id'][:8]} -> status=under_review")


def log_verification(record: dict):
    db.add_audit("verification", record.get("content_id", "-"),
                 record["creator_id"], record)
    print(f"[AUDIT] verification creator={record['creator_id']} "
          f"verified={record.get('verified')}")


def recent(limit: int = 50):
    return db.get_audit(limit)
