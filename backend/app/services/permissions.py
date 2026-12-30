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


# Quark302 endpoints a playback-only user may call: read-only status/listing/
# playlist lookups plus probe (link resolution). Everything else under
# /api/quark302 mutates accounts, config, tasks or sync state and needs the
# settings permission (which already covers global config and credentials);
# admins pass via allows(). Log clearing stays playback + clear_logs, the
# latter enforced separately in routers/logs.py.
_QUARK302_READONLY_GET = {
    "/api/quark302/status", "/api/quark302/tv/status", "/api/quark302/tv/folders",
    "/api/quark302/storages", "/api/quark302/tasks", "/api/quark302/files",
}


def _quark302_permission(method, path):
    if path == "/api/quark302/logs/clear":
        return "playback"
    if method == "GET" and (
        path in _QUARK302_READONLY_GET
        or path.startswith("/api/quark302/playlist/")
        or (path.startswith("/api/quark302/storages/")
            and path.rsplit("/", 1)[-1] in ("status", "folders"))
    ):
        return "playback"
    if method == "POST" and path.startswith("/api/quark302/probe/"):
        return "playback"
    return "settings"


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
    elif path.startswith("/api/quark302"):
        permission = _quark302_permission(request.method, path)
    elif path.startswith("/api/settings"):
        permission = "settings"
    elif path.startswith("/api/quark"):
        # Directory browsing serves both transfer and subscription target
        # picking, but creating directories on the drive is a transfer action.
        if path == "/api/quark/mkdir":
            if not allows(user, "transfer"):
                raise HTTPException(403, f"没有{PERMISSIONS['transfer']}权限，请联系管理员")
            return user
        if not (allows(user, "transfer") or allows(user, "subscriptions")):
            raise HTTPException(403, "没有网盘目标访问权限，请联系管理员")
        return user
    else:
        raise HTTPException(403, "未授权的管理接口")
    if not allows(user, permission):
        raise HTTPException(403, f"没有{PERMISSIONS[permission]}权限，请联系管理员")
    return user
