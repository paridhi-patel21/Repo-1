"""
MongoDB data access layer for BioAuthentic.

Two collections:
  - users:            one document per account (credentials + trained
                       keystroke-dynamics model, stored as base64-pickled bytes)
  - login_attempts:    audit log of every login attempt and its outcome
"""
import os
import pickle
import base64
from datetime import datetime, timezone

from pymongo import MongoClient
from dotenv import load_dotenv

load_dotenv()

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
DB_NAME = os.getenv("DB_NAME", "bioauthentic")

_client = None


def get_db():
    """Lazily create a single shared MongoClient / database handle."""
    global _client
    if _client is None:
        _client = MongoClient(MONGO_URI)
    return _client[DB_NAME]


def user_exists(username: str) -> bool:
    db = get_db()
    return db.users.find_one({"username": username}) is not None


def create_user(username: str, password_hash: bytes, model) -> None:
    """Persist a new user with their trained IsolationForest model."""
    db = get_db()
    model_b64 = base64.b64encode(pickle.dumps(model)).decode("utf-8")
    db.users.insert_one(
        {
            "username": username,
            "password_hash": password_hash.decode("utf-8"),
            "model": model_b64,
            "created_at": datetime.now(timezone.utc),
        }
    )


def get_user(username: str):
    db = get_db()
    return db.users.find_one({"username": username})


def load_model(user_doc: dict):
    """Deserialize the IsolationForest stored on a user document."""
    model_bytes = base64.b64decode(user_doc["model"])
    return pickle.loads(model_bytes)


def log_attempt(username: str, decision: str, score: float, password_ok: bool) -> None:
    """Append an audit record for every login attempt (accepted/rejected/flagged)."""
    db = get_db()
    db.login_attempts.insert_one(
        {
            "username": username,
            "timestamp": datetime.now(timezone.utc),
            "password_ok": password_ok,
            "decision": decision,      # "ACCEPTED" | "REJECTED_PASSWORD" | "FLAGGED_ANOMALY"
            "anomaly_score": score,
        }
    )
