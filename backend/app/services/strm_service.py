"""Dispatch only after a successful transfer. Never retry a transfer for a sync error."""
from app.quark302.runtime import runtime
from app.quark302.library import ACCOUNT, message
from app.services.smartstrm_service import trigger_smartstrm


async def after_transfer(settings, path, category, folder, transfer, enabled=True,
                         account_id=ACCOUNT, account_cookie=""):
    if not enabled:
        return {"ok": False, "skipped": True, "provider": "none", "message": "已跳过 STRM 同步"}
    lib = runtime.lib
    if account_id != ACCOUNT:
        # Additional accounts have their own output tasks. Never send their path
        # to the primary account's TV binding, default queue or global webhook.
        try:
            from app.services.transfer_accounts import resolve_transfer_target
            target = resolve_transfer_target(settings, account_id)
            if target.cookie != account_cookie:
                raise RuntimeError("账号凭据已变化，请手动核对同步任务")
            if not lib or not lib.config["enabled"] or account_id not in lib.clients:
                return {"provider": "quark302", "ok": False,
                        "message": "转存成功；请启用该账号的播放服务并配置 STRM 同步任务"}
            if lib.clients[account_id].account.get("cookie", "").strip() != account_cookie.strip():
                raise RuntimeError("播放账号凭据已变化，请手动核对同步任务")
            n = lib.storage_tasks.request_transfer(account_id, path, pending=bool(transfer.get("pending")))
            return {"provider": "quark302", "ok": True, "queued": True,
                    "message": f"已安排所选账号的 {n} 个 STRM 同步任务"}
        except Exception as e:
            return {"provider": "quark302", "ok": False,
                    "message": "转存成功，所选账号 STRM 未入队：" + (str(e) if isinstance(e, (ValueError, RuntimeError)) else message(e))}
    if lib and lib.config["enabled"] and lib.config.get("transfer_tv_aid"):
        try:
            aid=lib.config["transfer_tv_aid"]
            if aid not in lib.clients or lib.cookie_binding(settings.quark.cookie) != lib.config.get("transfer_cookie_binding"):
                raise RuntimeError("storage binding changed")
            n=lib.storage_tasks.request_transfer(aid,path,pending=bool(transfer.get("pending")))
            return {"provider":"quark302","ok":True,"queued":True,"message":f"转存成功，已安排 {n} 个对应播放账号的 STRM 同步任务"}
        except Exception as e:
            return {"provider":"quark302","ok":False,"message":"转存成功，STRM 联动未触发："+(message(e) if not isinstance(e,RuntimeError) else "主账号绑定已变化，请重新确认对应播放账号")}
    if runtime.lib and runtime.lib.config["enabled"] and ACCOUNT in runtime.lib.clients:
        try:
            if settings.quark.cookie.strip() != runtime.lib.configured_cookie:
                return {"provider": "quark302", "ok": False, "message": "夸克账号已变更，请手动同步"}
            pending = bool(transfer.get("pending"))
            runtime.lib.enqueue(path, folder, delay=30 if pending else 1)
            msg = "已加入 Quark302 同步队列"
            if pending:
                msg += "，等待夸克完成转存"
            if runtime.error:
                msg += "，代理未启动，请检查播放页"
            return {"provider": "quark302", "ok": True, "queued": True, "message": msg}
        except Exception as e:
            return {"provider": "quark302", "ok": False, "message": "Quark302 入队失败 · " + message(e)}
    result = await trigger_smartstrm(settings.smartstrm, path, category=category)
    return {**result, "provider": "smartstrm"}


def legacy_result(result):
    if result["provider"] == "quark302":
        return {"ok": False, "skipped": True, "message": "已由内置 Quark302 接管"}
    return result
