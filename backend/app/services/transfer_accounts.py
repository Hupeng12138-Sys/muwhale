"""Resolve an explicit write target without falling back to another Quark account."""
from dataclasses import dataclass
import hashlib
import hmac

from app.quark302.library import ACCOUNT
from app.quark302.runtime import runtime


@dataclass(frozen=True)
class TransferTarget:
    account_id: str
    name: str
    cookie: str
    token: str


def _rows(settings):
    lib = runtime.lib
    primary_name = (lib.config.get("primary_name") if lib else "") or "主存储账号（设置页）"
    yield ACCOUNT, primary_name, settings.quark.cookie.strip(), True
    if lib:
        for aid, name, cookie, _mobile, enabled in lib.cookie_stores.rows():
            yield aid, name, cookie.strip(), bool(enabled)


def _token(aid, cookie):
    # Opaque revision, not a raw credential or an unsalted cookie fingerprint.
    if runtime.lib is None:
        return ""
    return hmac.new(runtime.lib.key, (aid + "\0" + cookie).encode(), hashlib.sha256).hexdigest()


def list_transfer_accounts(settings):
    return [
        {"account_id": aid, "name": name, "available": enabled and bool(cookie),
         "reason": "已停用" if not enabled else "未配置 Cookie" if not cookie else "",
         "account_token": _token(aid, cookie) if enabled and cookie else ""}
        for aid, name, cookie, enabled in _rows(settings)
    ]


def resolve_transfer_target(settings, account_id=ACCOUNT, account_token=""):
    for aid, name, cookie, enabled in _rows(settings):
        if aid != account_id:
            continue
        if not enabled:
            raise ValueError("所选夸克账号已停用，请重新选择目标账号")
        if not cookie:
            raise ValueError("所选夸克账号未配置 Cookie，请在存储管理中配置")
        token = _token(aid, cookie)
        if account_token and not hmac.compare_digest(account_token, token):
            raise ValueError("所选账号凭据已变化，请刷新账号并重新预览后保存")
        return TransferTarget(aid, name, cookie, token)
    raise ValueError("所选夸克账号不存在；不会改存到主账号，请重新选择")


def validate_target(settings, target):
    from app.services.settings_service import get_settings
    current = resolve_transfer_target(get_settings(), target.account_id, target.token)
    if current.cookie != target.cookie:
        raise ValueError("目标账号凭据已变化，请重新选择")
    return current
