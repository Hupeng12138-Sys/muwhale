import sqlite3
from typing import Optional
from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from app.database import (
    ensure_subscription_unique_indexes,
    get_conn,
    get_subscription_conflicts_readonly,
    list_logs,
    now_str,
)
from app.models import SubscriptionCreate, SubscriptionUpdate
from app.services.scheduler_service import (
    get_subscription,
    list_subscriptions,
    run_subscription_check,
    sync_subscription_jobs,
)
from app.services.settings_service import build_default_save_dir, get_settings
from app.services.transfer_accounts import resolve_transfer_target
from app.services.scheduler_service import subscription_is_running

router = APIRouter(prefix="/api/subscriptions", tags=["subscriptions"])


@router.get("")
async def get_all_subscriptions():
    return {"items": list_subscriptions()}


@router.get("/conflicts")
async def get_subscription_conflicts():
    return get_subscription_conflicts_readonly()


@router.post("")
async def create_subscription(req: SubscriptionCreate, background_tasks: BackgroundTasks):
    settings = get_settings()
    try:
        target = resolve_transfer_target(settings, req.account_id, req.account_token)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    title_clean = req.title.strip()
    douban_clean = req.douban_id.strip()
    year_clean = req.year.strip()
    season_num = 1 if req.media_type == "movie" else max(int(req.season or 1), 1)
    save_dir = req.save_dir.strip() or build_default_save_dir(
        settings,
        title=title_clean,
        category=req.category,
        year=year_clean,
        season=season_num,
    )

    def _same_task_detail(existing_title: str) -> str:
        if req.media_type == "movie":
            return f"已存在《{existing_title}》的订阅，请前往「追剧」页管理已有订阅"
        return f"已存在《{existing_title}》第 {season_num} 季的订阅，请前往「追剧」页管理已有订阅，或修改季数追新季"

    ts = now_str()
    # Single atomic write transaction (BEGIN IMMEDIATE) + DB unique indexes prevent multi-process race duplicates
    try:
        with get_conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = None
            if req.tmdb_id is not None:
                existing = conn.execute(
                    "SELECT id, title, season FROM subscriptions WHERE account_id = ? AND media_type = ? AND tmdb_id = ? AND season = ?",
                    (target.account_id, req.media_type, req.tmdb_id, season_num),
                ).fetchone()
            if not existing and douban_clean:
                existing = conn.execute(
                    "SELECT id, title, season FROM subscriptions WHERE account_id = ? AND media_type = ? AND douban_id = ? AND season = ?",
                    (target.account_id, req.media_type, douban_clean, season_num),
                ).fetchone()
            if not existing:
                # Only match by title+year when IDs do not explicitly disagree
                candidates = conn.execute(
                    "SELECT id, title, year, tmdb_id, douban_id FROM subscriptions WHERE account_id = ? AND media_type = ? AND lower(title) = lower(?) AND season = ?",
                    (target.account_id, req.media_type, title_clean, season_num),
                ).fetchall()
                for cand in candidates:
                    if req.tmdb_id is not None and cand["tmdb_id"] is not None and req.tmdb_id != cand["tmdb_id"]:
                        continue
                    if douban_clean and cand["douban_id"] and douban_clean != cand["douban_id"]:
                        continue
                    if year_clean and cand["year"] and year_clean != cand["year"]:
                        continue
                    existing = cand
                    break

            if existing:
                raise HTTPException(status_code=409, detail=_same_task_detail(existing["title"]))

            dir_conflict = conn.execute(
                "SELECT id, title FROM subscriptions WHERE account_id = ? AND media_type = ? AND save_dir = ? AND season = ?",
                (target.account_id, req.media_type, save_dir, season_num),
            ).fetchone()
            if dir_conflict:
                raise HTTPException(
                    status_code=409,
                    detail=f"保存目录「{save_dir}」已被《{dir_conflict['title']}》占用，请修改保存目录后再创建",
                )

            cur = conn.execute(
                """
                INSERT INTO subscriptions (
                    title, original_title, media_type, category, year, poster_url,
                    douban_id, tmdb_id, season, total_episodes, quality_prefer,
                    save_dir, bound_share_url, bound_share_pwd, schedule_cron,
                    next_air_date, auto_rename, enabled, status, created_at, updated_at, account_id, account_token, start_episode
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?)
                """,
                (
                    title_clean,
                    req.original_title,
                    req.media_type,
                    req.category,
                    year_clean,
                    req.poster_url,
                    douban_clean,
                    req.tmdb_id,
                    season_num,
                    req.total_episodes,
                    req.quality_prefer,
                    save_dir,
                    req.bound_share_url.strip(),
                    req.bound_share_pwd.strip(),
                    req.schedule_cron.strip() or "0 */4 * * *",
                    req.next_air_date,
                    1 if req.auto_rename else 0,
                    1 if req.enabled else 0,
                    ts,
                    ts,
                    target.account_id,
                    target.token,
                    1 if req.media_type == 'movie' else req.start_episode,
                ),
            )
            sub_id = cur.lastrowid
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail=_same_task_detail(title_clean))

    sync_subscription_jobs()
    if req.run_immediately:
        background_tasks.add_task(run_subscription_check, sub_id)

    return {"ok": True, "item": get_subscription(sub_id)}


@router.patch("/{sub_id}")
async def update_subscription(sub_id: int, req: SubscriptionUpdate):
    existing = get_subscription(sub_id, include_account_token=True)  # internal compare only; responses strip it
    if not existing:
        raise HTTPException(status_code=404, detail="订阅不存在")

    data = req.model_dump(exclude_none=True)
    if not data:
        return {"ok": True, "item": {k: v for k, v in existing.items() if k != "account_token"}}

    new_account = data.get("account_id", existing.get("account_id", "cineflow"))
    changing_target = bool({"account_id", "account_token", "save_dir", "season"}.intersection(data))
    if (changing_target or 'start_episode' in data) and subscription_is_running(sub_id):
        raise HTTPException(status_code=409, detail="订阅正在检查或转存，请结束后再修改目标或起始集数")
    if existing['media_type'] == 'movie' and data.get('start_episode', 1) != 1:
        raise HTTPException(status_code=400, detail='电影订阅不使用起始集数')
    if changing_target:
        try:
            target = resolve_transfer_target(get_settings(), new_account, data.get("account_token", ""))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        data["account_id"] = target.account_id
        data["account_token"] = target.token
    media_type = existing["media_type"]
    new_title = (data.get("title") if "title" in data else existing["title"]).strip()
    new_category = data.get("category", existing["category"])
    new_season = 1 if media_type == "movie" else max(int(data.get("season", existing["season"]) or 1), 1)
    tmdb_id = existing.get("tmdb_id")
    douban_id = (existing.get("douban_id") or "").strip()
    year_val = (existing.get("year") or "").strip()

    if "save_dir" in data:
        new_save_dir = data["save_dir"].strip()
    else:
        new_save_dir = existing["save_dir"].strip()
        if "season" in data and media_type != "movie" and new_season != existing["season"]:
            settings = get_settings()
            prev_auto_dir = build_default_save_dir(
                settings,
                title=existing["title"],
                category=existing["category"],
                year=year_val,
                season=existing["season"],
            )
            if new_save_dir == prev_auto_dir:
                new_save_dir = build_default_save_dir(
                    settings,
                    title=new_title,
                    category=new_category,
                    year=year_val,
                    season=new_season,
                )
                data["save_dir"] = new_save_dir

    if "title" in data:
        data["title"] = new_title
    if "season" in data:
        data["season"] = new_season
    if "save_dir" in data:
        data["save_dir"] = new_save_dir

    def _same_task_detail(other_title: str) -> str:
        if media_type == "movie":
            return f"已存在《{other_title}》的订阅，请管理已有订阅"
        return f"已存在《{other_title}》第 {new_season} 季的订阅，请管理已有订阅或选择其他季数"

    if changing_target and (new_account != existing.get("account_id", "cineflow") or
                            new_save_dir != existing["save_dir"] or new_season != existing["season"] or
                            data.get("account_token", "") != existing.get("account_token", "")):
        data["saved_episodes"] = "[]"
        data['saved_files'] = '[]'
        data["last_result"] = "目标已重新确认，下一次检查将按起始集数向新账号和目录补齐"
    sets = []
    vals = []
    for k, v in data.items():
        if isinstance(v, bool):
            v = 1 if v else 0
        sets.append(f"{k} = ?")
        vals.append(v)
    sets.append("updated_at = ?")
    vals.append(now_str())
    vals.append(sub_id)

    # Allow pausing an existing (even historically conflicting) subscription without blocking on unchanged fields
    is_disable_only = set(data.keys()) == {"enabled"} and data["enabled"] is False

    try:
        with get_conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if not is_disable_only:
                other = None
                if tmdb_id is not None:
                    other = conn.execute(
                        "SELECT id, title FROM subscriptions WHERE id != ? AND account_id = ? AND media_type = ? AND tmdb_id = ? AND season = ?",
                        (sub_id, new_account, media_type, tmdb_id, new_season),
                    ).fetchone()
                if not other and douban_id:
                    other = conn.execute(
                        "SELECT id, title FROM subscriptions WHERE id != ? AND account_id = ? AND media_type = ? AND douban_id = ? AND season = ?",
                        (sub_id, new_account, media_type, douban_id, new_season),
                    ).fetchone()
                if not other:
                    candidates = conn.execute(
                        "SELECT id, title, year, tmdb_id, douban_id FROM subscriptions WHERE id != ? AND account_id = ? AND media_type = ? AND lower(title) = lower(?) AND season = ?",
                        (sub_id, new_account, media_type, new_title, new_season),
                    ).fetchall()
                    for cand in candidates:
                        if tmdb_id is not None and cand["tmdb_id"] is not None and tmdb_id != cand["tmdb_id"]:
                            continue
                        if douban_id and cand["douban_id"] and douban_id != cand["douban_id"]:
                            continue
                        if year_val and cand["year"] and year_val != cand["year"]:
                            continue
                        other = cand
                        break

                if other:
                    raise HTTPException(status_code=409, detail=_same_task_detail(other["title"]))

                dir_conflict = conn.execute(
                    "SELECT id, title FROM subscriptions WHERE id != ? AND account_id = ? AND media_type = ? AND save_dir = ? AND season = ?",
                    (sub_id, new_account, media_type, new_save_dir, new_season),
                ).fetchone()
                if dir_conflict:
                    raise HTTPException(
                        status_code=409,
                        detail=f"保存目录「{new_save_dir}」已被《{dir_conflict['title']}》占用，请修改保存目录",
                    )

            conn.execute(f"UPDATE subscriptions SET {', '.join(sets)} WHERE id = ?", vals)
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail=_same_task_detail(new_title))

    ensure_subscription_unique_indexes()
    sync_subscription_jobs()
    return {"ok": True, "item": get_subscription(sub_id)}


@router.delete("/{sub_id}")
async def delete_subscription(sub_id: int):
    if subscription_is_running(sub_id):
        raise HTTPException(status_code=409, detail="订阅正在转存，请稍后删除")
    with get_conn() as conn:
        conn.execute("DELETE FROM subscriptions WHERE id = ?", (sub_id,))
    ensure_subscription_unique_indexes()
    sync_subscription_jobs()
    return {"ok": True}


@router.post("/{sub_id}/run")
async def run_subscription_now(sub_id: int):
    res = await run_subscription_check(sub_id)
    return res


@router.get("/logs/all")
async def get_transfer_logs(limit: int = Query(100, ge=1, le=500), subscription_id: Optional[int] = Query(None)):
    return {"items": list_logs(limit=limit, subscription_id=subscription_id)}
