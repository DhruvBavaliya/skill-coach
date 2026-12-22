import hashlib
import secrets

from api.db import find_user

SESSIONS = {}


def login(email, password):
    user = find_user(email)
    if not user or user["hash"] != hashlib.sha256(password.encode()).hexdigest():
        return None
    token = secrets.token_hex(16)
    SESSIONS[token] = user["id"]
    return token


def current_user(token):
    return SESSIONS.get(token)
