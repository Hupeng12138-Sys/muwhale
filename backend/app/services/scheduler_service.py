import json
import logging
from typing import Any, Dict, List, Optional, Tuple
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.database import add_log, get_conn, now_str, parse_json_list
from app.services.notify_service import send_notification
from app.services.pansou_service import ranked_shares, search_quark_resources
from app.services.quark_service import QuarkClient, extract_episode_number, parse_share_id, VIDEO_EXTS, SUB_EXTS
from app.services.settings_service import get_settings
from app.services.strm_service import after_transfer, legacy_result
from app.services.transfer_accounts import list_transfer_accounts, resolve_transfer_target, validate_target

logger = logging.getLogger("quarkpilot.scheduler")

scheduler = AsyncIOScheduler()
_running_subscriptions = set()


def subscription_is_running(sub_id):
    return sub_id in _running_subscriptions


def _public_subscription(row, include_account_token=False):
    d = dict(row)
    if not include_account_token:
        # HMAC revision fingerprint: internal credential-change check only, never expose via API.
        d.pop("account_token", None)
    d["saved_episodes"] = parse_json_list(d.get("saved_episodes"))
    d['saved_files'] = parse_json_list(d.get('saved_files'))
    d["enabled"] = bool(d.get("enabled"))
    d["auto_rename"] = bool(d.get("auto_rename"))
    accounts = {v["account_id"]: v for v in list_transfer_accounts(get_settings())}
    target = accounts.get(d.get("account_id", "cineflow"))
    d["account_name"] = target["name"] if target else "已移除的账号"
    return d


def get_subscription(sub_id: int, include_account_token: bool = False) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM subscriptions WHERE id = ?", (sub_id,)).fetchone()
        if not row:
            return None
        return _public_subscription(row, include_account_token=include_account_token)


def list_subscriptions() -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM subscriptions ORDER BY id DESC").fetchall()
        return [_public_subscription(row) for row in rows]


def _saved_file_key(item):
    return ('dir:' if item.get('dir') else 'file:') + str(item.get('file_name', '')).strip().casefold()


async def _pick_files_from_share(
    quark: QuarkClient,
    share_url: str,
    passcode: str,
    saved_eps: List[int],
    media_type: str,
    quark_settings,
    start_episode=1,
    saved_files=None,
) -> Tuple[str, str, str, List[Dict[str, Any]], List[int]]:
    pwd_id = parse_share_id(share_url)
    stoken, _ = await quark.get_stoken(pwd_id, passcode)
    pdir_fid, candidates = await quark.collect_save_candidates(pwd_id, stoken, quark_settings)

    saved_set = set(saved_eps)
    selected: List[Dict[str, Any]] = []
    new_eps: List[int] = []
    known_files = set(saved_files or [])
    selected_names, selected_videos = set(), set()

    for item in candidates:
        key = _saved_file_key(item)
        if key in known_files or key in selected_names:
            continue
        if item.get("dir"):
            # If it's a movie or nothing saved yet and only folders exist, allow saving folder
            if not saved_set and media_type == "movie":
                selected.append(item)
                selected_names.add(key)
            continue
        name = item.get('file_name', '').lower()
        video = any(name.endswith(ext) for ext in VIDEO_EXTS)
        if not video and not any(name.endswith(ext) for ext in SUB_EXTS):
            continue
        ep = extract_episode_number(item.get("file_name", "")) if media_type != 'movie' else None
        if ep is not None:
            if ep >= start_episode and ep not in saved_set and (not video or ep not in selected_videos):
                selected.append(item)
                selected_names.add(key)
                if video:
                    selected_videos.add(ep)
                    new_eps.append(ep)
        else:
            if media_type == 'movie' or (start_episode == 1 and not saved_set):
                selected.append(item)
                selected_names.add(key)

    return pwd_id, stoken, pdir_fid, selected, sorted(set(new_eps))


async def run_subscription_check(sub_id: int) -> Dict[str, Any]:
    if sub_id in _running_subscriptions:
        return {"ok": False, "message": "该订阅正在检查或转存"}
    _running_subscriptions.add(sub_id)
    try:
        return await _run_subscription_check(sub_id)
    finally:
        _running_subscriptions.discard(sub_id)


async def _run_subscription_check(sub_id: int) -> Dict[str, Any]:
    sub = get_subscription(sub_id, include_account_token=True)
    if not sub:
        return {"ok": False, "message": "订阅不存在"}

    settings = get_settings()
    title = sub["title"]
    saved_eps: List[int] = [int(x) for x in sub.get("saved_episodes", []) if str(x).isdigit()]
    saved_files = sub.get('saved_files', [])
    start_episode = sub.get('start_episode', 1)

    try:
        target = resolve_transfer_target(settings, sub.get("account_id", "cineflow"), sub.get("account_token", ""))
        quark = QuarkClient(target.cookie)
    except Exception as e:
        msg = f"夸克未就绪: {e}"
        _update_sub_status(sub_id, msg)
        return {"ok": False, "message": msg}

    chosen_share_url = ""
    chosen_share_pwd = ""
    pwd_id = ""
    stoken = ""
    pdir_fid = "0"
    to_save: List[Dict[str, Any]] = []
    new_eps: List[int] = []

    # 1. Try bound share link first
    if sub.get("bound_share_url"):
        try:
            pwd_id, stoken, pdir_fid, to_save, new_eps = await _pick_files_from_share(
                quark,
                sub["bound_share_url"],
                sub.get("bound_share_pwd", ""),
                saved_eps,
                sub["media_type"],
                settings.quark,
                start_episode, saved_files,
            )
            if to_save:
                chosen_share_url = sub["bound_share_url"]
                chosen_share_pwd = sub.get("bound_share_pwd", "")
        except Exception as e:
            logger.warning("Bound share failed for %s: %s", title, e)

    # 2. Fallback to PanSou search
    if not to_save:
        try:
            search_kw = f"{title} 第{sub['season']}季" if sub["media_type"] == "tv" and sub.get("season", 1) > 1 else title
            results = await search_quark_resources(
                settings.pansou,
                search_kw,
                refresh=True,
                quality_prefer=sub.get("quality_prefer") or "4K,2160P,1080P",
            )
            async def load(res):
                return await _pick_files_from_share(
                    quark, res["url"], res.get("password", ""), saved_eps,
                    sub["media_type"], settings.quark, start_episode, saved_files,
                )

            preference = search_kw + " " + (sub.get("quality_prefer") or "")
            async for res, picked in ranked_shares(results[:6], load, preference, []):
                pwd_id, stoken, pdir_fid, to_save, new_eps = picked
                chosen_share_url = res["url"]
                chosen_share_pwd = res.get("password", "")
                break
        except Exception as e:
            msg = f"PanSou 搜索失败: {e}"
            _update_sub_status(sub_id, msg)
            add_log(title=title, action="subscribe_check", status="error", message=msg, subscription_id=sub_id, account_id=sub.get("account_id", "cineflow"))
            await send_notification(settings.notify, f"追剧搜索失败: {title}", msg, is_error=True)
            return {"ok": False, "message": msg}

    if not to_save:
        msg = (f'暂无第 {start_episode} 集及之后的新剧集（无法识别集数的文件会跳过）'
               if sub['media_type'] != 'movie' and start_episode > 1 else '暂无新剧集更新')
        _update_sub_status(sub_id, msg)
        add_log(title=title, action="subscribe_check", status="skipped", message=msg, subscription_id=sub_id, account_id=sub.get("account_id", "cineflow"))
        return {"ok": True, "updated": False, "message": msg}

    # 3. Ensure target folder & save files
    try:
        validate_target(settings, target)
        target_fid, normalized_dir = await quark.ensure_path(sub["save_dir"])
        fid_list = [f["fid"] for f in to_save]
        token_list = [f["share_fid_token"] for f in to_save]
        validate_target(settings, target)
        save_res = await quark.save_share_files(
            pwd_id=pwd_id,
            stoken=stoken,
            to_pdir_fid=target_fid,
            fid_list=fid_list,
            fid_token_list=token_list,
            pdir_fid=pdir_fid,
        )
        if not save_res.get('ok'):
            raise RuntimeError(save_res.get('message') or '转存未成功')

        merged_eps = sorted(set(saved_eps + new_eps))
        merged_files = sorted(set(saved_files) | {_saved_file_key(item) for item in to_save})
        ep_desc = ", ".join(f"E{e:02d}" for e in new_eps) if new_eps else f"{len(to_save)}个文件"

        # Persist transfer progress before any downstream STRM/webhook work.
        with get_conn() as conn:
            conn.execute('UPDATE subscriptions SET saved_episodes=?,saved_files=?,updated_at=? WHERE id=?',
                         (json.dumps(merged_eps), json.dumps(merged_files), now_str(), sub_id))
        try:
            strm_res = await after_transfer(settings, normalized_dir, sub["category"], target_fid, save_res, account_id=target.account_id, account_cookie=target.cookie)
        except Exception:
            logger.exception('STRM dispatch failed after successful subscription transfer %s', sub_id)
            strm_res = {'ok': False, 'provider': 'none', 'message': '转存已记录，STRM 联动失败，请在播放页重新同步'}

        summary = f"{target.name} → {normalized_dir} · 转存成功 ({ep_desc}) · {strm_res['message']}"
        with get_conn() as conn:
            conn.execute(
                """
                UPDATE subscriptions
                SET saved_episodes = ?, bound_share_url = ?, bound_share_pwd = ?,
                    last_checked_at = ?, last_result = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    json.dumps(merged_eps),
                    chosen_share_url or sub.get("bound_share_url", ""),
                    chosen_share_pwd or sub.get("bound_share_pwd", ""),
                    now_str(),
                    summary,
                    now_str(),
                    sub_id,
                ),
            )

        add_log(
            title=title,
            action="subscribe_save",
            status="success",
            message=summary,
            subscription_id=sub_id,
            share_url=chosen_share_url,
            save_dir=normalized_dir,
            files_count=len(to_save),
            episodes=ep_desc,
            smartstrm_triggered=bool(legacy_result(strm_res).get("ok")),
            quark302_queued=bool(strm_res.get("queued")),
            account_id=target.account_id,
        )

        notify_body = (
            f"影视: {title}\n"
            f"新增: {ep_desc} ({len(to_save)} 个文件)\n"
            f"目录: {normalized_dir}\n"
            f"{strm_res['message']}"
        )
        await send_notification(settings.notify, f"追剧更新入库: {title}", notify_body, is_error=False)
        return {"ok": True, "updated": True, "message": summary, "save_res": save_res,
                "smartstrm": legacy_result(strm_res), "strm": strm_res}
    except Exception as e:
        msg = f"转存失败: {e}"
        _update_sub_status(sub_id, msg)
        add_log(
            title=title,
            action="subscribe_save",
            status="error",
            message=msg,
            subscription_id=sub_id,
            share_url=chosen_share_url,
            save_dir=sub["save_dir"],
            account_id=sub.get("account_id", "cineflow"),
        )
        await send_notification(settings.notify, f"追剧转存失败: {title}", msg, is_error=True)
        return {"ok": False, "message": msg}


def _update_sub_status(sub_id: int, message: str):
    with get_conn() as conn:
        conn.execute(
            "UPDATE subscriptions SET last_checked_at = ?, last_result = ?, updated_at = ? WHERE id = ?",
            (now_str(), message, now_str(), sub_id),
        )


def sync_subscription_jobs():
    for job in scheduler.get_jobs():
        if job.id.startswith("sub_"):
            scheduler.remove_job(job.id)

    seen_tmdb = set()
    seen_douban = set()
    seen_savedir = set()

    # Process oldest first so the original subscription keeps scheduling priority when legacy conflicts exist
    for sub in sorted(list_subscriptions(), key=lambda x: x["id"]):
        if not sub["enabled"]:
            continue

        account = sub.get("account_id", "cineflow")
        mtype = sub.get("media_type") or "tv"
        season = sub.get("season") or 1
        tmdb_key = (account, mtype, sub["tmdb_id"], season) if sub.get("tmdb_id") is not None else None
        douban_key = (account, mtype, sub["douban_id"].strip(), season) if (sub.get("douban_id") or "").strip() else None
        dir_key = (account, mtype, (sub.get("save_dir") or "").strip(), season)

        if (tmdb_key and tmdb_key in seen_tmdb) or (douban_key and douban_key in seen_douban) or (dir_key in seen_savedir):
            logger.warning("Skipping duplicate conflicting subscription job sub_%s (%s)", sub["id"], sub.get("title"))
            continue

        if tmdb_key:
            seen_tmdb.add(tmdb_key)
        if douban_key:
            seen_douban.add(douban_key)
        seen_savedir.add(dir_key)

        cron_expr = (sub.get("schedule_cron") or "0 */4 * * *").strip()
        try:
            trigger = CronTrigger.from_crontab(cron_expr)
        except Exception:
            trigger = CronTrigger.from_crontab("0 */4 * * *")

        scheduler.add_job(
            run_subscription_check,
            trigger=trigger,
            args=[sub["id"]],
            id=f"sub_{sub['id']}",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
