import json
import secrets
import sqlite3
from typing import Literal, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StrictBool
from app.database import get_conn, now_str
from app.services.auth_service import AUTH_KEY, _hash_password, _owner, _public_user, get_auth_config
from app.services.permissions import PERMISSIONS, normalize_permissions, require_admin

router = APIRouter(prefix="/api/auth/users", tags=["users"], dependencies=[Depends(require_admin)])


class UserCreate(BaseModel):
    username: str = Field(min_length=2, max_length=40, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=128)
    role: Literal["admin", "user"] = "user"
    permissions: list[str] = Field(default_factory=lambda: ["discover"], max_length=16)
    enabled: bool = True


class UserUpdate(BaseModel):
    username: Optional[str] = Field(None, min_length=2, max_length=40, pattern=r"^[A-Za-z0-9_.-]+$")
    password: Optional[str] = Field(None, min_length=8, max_length=128)
    role: Optional[Literal["admin", "user"]] = None
    permissions: Optional[list[str]] = Field(None, max_length=16)
    enabled: Optional[bool] = None


class ConfirmRequest(BaseModel):
    confirmed: StrictBool = False


def validate_permissions(values):
    if any(v not in PERMISSIONS for v in values):
        raise HTTPException(400, "包含未知权限")
    return normalize_permissions(values)


@router.get("")
async def list_users():
    owner = _owner(get_auth_config())
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM users ORDER BY created_at,id").fetchall()
    return {"items": [owner] + [_public_user(r) for r in rows],
            "permission_options": [{"id": k, "label": v} for k, v in PERMISSIONS.items()], "max_users": 100}


@router.post("")
async def create_user(req: UserCreate):
    permissions = validate_permissions(req.permissions)
    user_id, timestamp = secrets.token_hex(16), now_str()
    try:
        with get_conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            cfg = json.loads(conn.execute("SELECT value FROM app_settings WHERE key=?", (AUTH_KEY,)).fetchone()[0])
            if req.username.casefold() == cfg["username"].casefold():
                raise HTTPException(409, "用户名已被使用")
            if conn.execute("SELECT count(*) FROM users").fetchone()[0] >= 100:
                raise HTTPException(400, "最多添加 100 个用户")
            conn.execute("INSERT INTO users VALUES(?,?,?,?,?,?,?,?,?)",
                         (user_id, req.username, _hash_password(req.password), secrets.token_hex(32), req.role,
                          json.dumps(permissions), int(req.enabled), timestamp, timestamp))
            row = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    except sqlite3.IntegrityError:
        raise HTTPException(409, "用户名已被使用") from None
    return {"ok": True, "item": _public_user(row)}


@router.patch("/{user_id}")
async def update_user(user_id: str, req: UserUpdate, actor=Depends(require_admin)):
    if user_id == "owner":
        raise HTTPException(400, "原管理员受保护，请在修改当前账号密码中管理其登录信息")
    data = req.model_dump(exclude_none=True)
    if "permissions" in data:
        data["permissions"] = json.dumps(validate_permissions(data["permissions"]))
    if actor["id"] == user_id and (data.get("role") == "user" or data.get("enabled") is False or "password" in data or "username" in data):
        raise HTTPException(400, "不能停用或降级自己；修改自己的密码请使用个人密码入口")
    try:
        with get_conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            old = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
            if not old:
                raise HTTPException(404, "用户不存在")
            cfg = json.loads(conn.execute("SELECT value FROM app_settings WHERE key=?", (AUTH_KEY,)).fetchone()[0])
            if "username" in data and data["username"].casefold() == cfg["username"].casefold():
                raise HTTPException(409, "用户名已被使用")
            if "password" in data:
                data["password_hash"] = _hash_password(data.pop("password"))
                data["token_secret"] = secrets.token_hex(32)
            if data.get("enabled") is False or ("username" in data and data["username"] != old["username"]):
                data["token_secret"] = secrets.token_hex(32)
            if "enabled" in data:
                data["enabled"] = int(data["enabled"])
            data["updated_at"] = now_str()
            conn.execute("UPDATE users SET " + ",".join(k + "=?" for k in data) + " WHERE id=?", [*data.values(), user_id])
            row = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    except sqlite3.IntegrityError:
        raise HTTPException(409, "用户名已被使用") from None
    return {"ok": True, "item": _public_user(row)}


@router.delete("/{user_id}")
async def delete_user(user_id: str, req: ConfirmRequest, actor=Depends(require_admin)):
    if not req.confirmed:
        raise HTTPException(400, "请明确确认删除用户")
    if user_id == "owner" or user_id == actor["id"]:
        raise HTTPException(400, "不能删除原管理员或自己")
    with get_conn() as conn:
        removed = conn.execute("DELETE FROM users WHERE id=?", (user_id,)).rowcount
    if not removed:
        raise HTTPException(404, "用户不存在")
    return {"ok": True}
