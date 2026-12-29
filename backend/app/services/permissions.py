"""Column access is checked on the server, independently of navigation rendering."""
from fastapi import HTTPException, Request

PERMISSIONS = {
    "discover": "发现", "subscriptions": "追剧", "playback": "播放",
    "logs": "调度日志", "settings": "设置", "transfer": "网盘转存", "clear_logs": "清空日志",
}


def normalize_permissions(values):
    return [key for key in PERMISSIONS if key == "discover" or key in values]


def allows(user, permission):
    return user["role"] == "admin" or permission in user["permissions"]


def require_permission(permission):
    def dependency(request: Request):
        from .auth_service import require_principal
        user = require_principal(request)
        if not allows(user, permission):
            raise HTTPException(403, f"没有{PERMISSIONS[permission]}权限，请联系管理员")
        return user
    return dependency


def require_admin(request: Request):
    from .auth_service import require_principal
    user = require_principal(request)
    if user["role"] != "admin":
        raise HTTPException(403, "仅管理员可管理用户")
    return user


def require_access(request: Request):
    from .auth_service import require_principal
    user = require_principal(request)
    path = request.url.path.rstrip("/")
    if path.startswith("/api/subscriptions/logs/"):
        permission = "logs"
    elif path.startswith("/api/subscriptions"):
        permission = "subscriptions"
    elif path == "/api/pansou/search" or path.startswith("/api/discover"):
        permission = "discover"
    elif path.startswith("/api/pansou"):
        permission = "transfer"
    elif path.startswith("/api/quark302/integration-config") or path.startswith("/api/settings"):
        permission = "settings"
    elif path.startswith("/api/quark302"):
        permission = "playback"
    elif path.startswith("/api/quark"):
        if not (allows(user, "transfer") or allows(user, "subscriptions")):
            raise HTTPException(403, "没有网盘目标访问权限，请联系管理员")
        return user
    else:
        raise HTTPException(403, "未授权的管理接口")
    if not allows(user, permission):
        raise HTTPException(403, f"没有{PERMISSIONS[permission]}权限，请联系管理员")
    return user
