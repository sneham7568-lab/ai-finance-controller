import hashlib
import hmac
import json
import os
import re
import time
from pathlib import Path

USERS_FILE = "users.json"
ROLES = ("admin", "reviewer", "viewer")
MAX_FAILS = 5
LOCK_SECONDS = 300
ITERATIONS = 200_000
NAME_RE = re.compile(r"^[a-z0-9_.-]{3,32}$")


def _hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS).hex()


class Users:
    def __init__(self, root):
        self.path = Path(root) / USERS_FILE
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}

    def _save(self):
        self.path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")

    def empty(self):
        return not self.data

    def create(self, username, password, role="viewer"):
        name = username.strip().lower()
        if role not in ROLES:
            raise ValueError("unknown role")
        if not NAME_RE.match(name):
            return False, "Username must be 3 to 32 characters: letters, digits, dot, dash or underscore."
        if len(password) < 8:
            return False, "Password must be at least 8 characters."
        if name in self.data:
            return False, "That username is taken."
        salt = os.urandom(16)
        self.data[name] = dict(salt=salt.hex(), hash=_hash(password, salt), role=role, fails=0, locked_until=0)
        self._save()
        return True, name

    def sign_in(self, username, password):
        name = username.strip().lower()
        u = self.data.get(name)
        now = time.time()
        if u and u["locked_until"] > now:
            return None, f"Account locked. Try again in {int(u['locked_until'] - now) // 60 + 1} minute(s)."
        ok = bool(u) and hmac.compare_digest(_hash(password, bytes.fromhex(u["salt"])), u["hash"])
        if not ok:
            if u:
                u["fails"] += 1
                if u["fails"] >= MAX_FAILS:
                    u["locked_until"], u["fails"] = now + LOCK_SECONDS, 0
                self._save()
            return None, "Wrong username or password."
        u["fails"], u["locked_until"] = 0, 0
        self._save()
        return dict(username=name, role=u["role"]), ""