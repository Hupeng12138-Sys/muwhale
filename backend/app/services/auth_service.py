import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Any, Dict, Optional, Tuple
from fastapi import HTTPException, Request
from app.database import get_conn, now_str
from .permissions import PERMISSIONS, normalize_permissions

AUTH_KEY = "auth_config"
TOKEN_TTL_SECONDS = 60 * 60 * 24 * 30


def _hash_password(password: str, salt: Optional[str] = None) -> str:
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120000)
    return f"{salt}${dk.hex()}"


def _verify_password(password: str, stored: str) -> bool:
    try:
        salt, _ = stored.split("$", 1)
        return hmac.compare_digest(_hash_password(password, salt), stored)
    except Exception:
        return False


def get_auth_config() -> Dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT value FROM app_settings WHERE key=?", (AUTH_KEY,)).fetchone()
    if row:
        cfg = json.loads(row["value"])
        if not cfg.get("enabled", True):
            cfg["enabled"] = True  # Multi-user permissions require authenticated requests.
            _save_auth_config(cfg)
        return cfg
    cfg = {"enabled": True, "username": os.environ.get("ADMIN_USER", "admin"),
           "password_hash": _hash_password(os.environ.get("ADMIN_PASS", "admin123")),
           "secret": secrets.token_hex(32), "is_default_password": True}
    _save_auth_config(cfg)
    return cfg


def _save_auth_config(cfg, conn=None):
    sql = "INSERT INTO app_settings(key,value,updated_at) VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at"
    values = (AUTH_KEY, json.dumps(cfg), now_str())
    if conn is not None:
        conn.execute(sql, values)
    else:
        with get_conn() as db:
            db.execute(sql, values)


def create_token(username: str, secret: str, user_id=None) -> str:
    payload = {"u": username, "exp": int(time.time()) + TOKEN_TTL_SECONDS}
    if user_id is not None:
        payload["sub"] = user_id
    body = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode("ascii")
    sig = hmac.new(secret.encode(), body.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def _owner(cfg):
    return {"id": "owner", "username": cfg["username"], "role": "admin", "enabled": True,
            "permissions": list(PERMISSIONS), "is_owner": True,
            "is_default_password": bool(cfg.get("is_default_password", False))}


def _public_user(row):
    return {"id": row["id"], "username": row["username"], "role": row["role"],
            "enabled": bool(row["enabled"]), "permissions": list(PERMISSIONS) if row["role"] == "admin" else normalize_permissions(json.loads(row["permissions"])),
            "is_owner": False, "is_default_password": False,
            "created_at": row["created_at"], "updated_at": row["updated_at"]}


def principal_from_token(token):
    if not token or len(token) > 8192 or "." not in token:
        return None
    try:
        body, sig = token.rsplit(".", 1)
        payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        if not isinstance(payload, dict) or not isinstance(payload.get("exp"), (int, float)) or payload["exp"] < time.time():
            return None
        if "sub" in payload:
            with get_conn() as conn:
                row = conn.execute("SELECT * FROM users WHERE id=?", (payload["sub"],)).fetchone()
            if not row or not row["enabled"] or row["username"] != payload.get("u"):
                return None
            secret, principal = row["token_secret"], _public_user(row)
        else:
            cfg = get_auth_config()
            if payload.get("u") != cfg["username"]:
                return None
            secret, principal = cfg["secret"], _owner(cfg)
        expected = hmac.new(secret.encode(), body.encode("ascii"), hashlib.sha256).hexdigest()
        return principal if hmac.compare_digest(sig, expected) else None
    except Exception:
        return None


def verify_token(token: str) -> Optional[str]:
    user = principal_from_token(token)
    return user["username"] if user else None


def authenticate_user(username: str, password: str) -> Tuple[bool, str]:
    cfg = get_auth_config()
    if username.strip().casefold() == cfg["username"].casefold():
        if _verify_password(password, cfg["password_hash"]):
            return True, create_token(cfg["username"], cfg["secret"])
    else:
        with get_conn() as conn:
            row = conn.execute("SELECT * FROM users WHERE username=? COLLATE NOCASE", (username.strip(),)).fetchone()
        if row and row["enabled"] and _verify_password(password, row["password_hash"]):
            return True, create_token(row["username"], row["token_secret"], row["id"])
    return False, "用户名或密码错误"


def update_credentials(current_password, new_username, new_password, user=None):
    get_auth_config()
    if user and not user.get("is_owner"):
        with get_conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()
            if not row or not row["enabled"] or not _verify_password(current_password, row["password_hash"]):
                return False, "当前密码不正确", None
            if not new_password or not 8 <= len(new_password) <= 128:
                return False, "新密码须为 8–128 个字符", None
            if new_username.strip() and new_username.strip() != row["username"]:
                return False, "请联系管理员修改用户名", None
            secret = secrets.token_hex(32)
            conn.execute("UPDATE users SET password_hash=?,token_secret=?,updated_at=? WHERE id=?",
                         (_hash_password(new_password), secret, now_str(), row["id"]))
            return True, "密码已更新", create_token(row["username"], secret, row["id"])
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        stored = conn.execute("SELECT value FROM app_settings WHERE key=?", (AUTH_KEY,)).fetchone()
        cfg = json.loads(stored[0])
        if not _verify_password(current_password, cfg["password_hash"]):
            return False, "当前密码不正确", None
        uname = new_username.strip() or cfg["username"]
        if not 2 <= len(uname) <= 64:
            return False, "用户名须为 2–64 个字符", None
        if conn.execute("SELECT 1 FROM users WHERE username=? COLLATE NOCASE", (uname,)).fetchone():
            return False, "用户名已被使用", None
        if new_password and not 4 <= len(new_password) <= 128:
            return False, "新密码须为 4–128 个字符", None
        cfg["username"] = uname
        if new_password:
            cfg["password_hash"] = _hash_password(new_password)
            cfg["is_default_password"] = False
        cfg["secret"] = secrets.token_hex(32)
        _save_auth_config(cfg, conn)
    return True, "账号密码已更新", create_token(cfg["username"], cfg["secret"])


def request_token(request):
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.cookies.get("qp_token", "") if request.url.path == "/api/discover/image" else ""


def require_principal(request: Request):
    if getattr(request.state, "principal", None) is not None:
        return request.state.principal
    user = principal_from_token(request_token(request))
    if not user:
        raise HTTPException(401, "请先登录")
    request.state.principal = user
    return user


def require_auth(request: Request) -> str:
    return require_principal(request)["username"]
