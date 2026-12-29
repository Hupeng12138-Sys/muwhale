from typing import Optional
from urllib.parse import urlsplit
import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from app.services.auth_service import require_auth
from app.services.media_service import (
    DOUBAN_HEADERS,
    enrich_with_tmdb,
    fetch_douban_list,
    fetch_douban_recommend,
    fetch_tmdb_by_year,
    fetch_tmdb_list,
    get_media_detail,
    search_media,
)
from app.services.settings_service import get_settings

router = APIRouter(prefix="/api/discover", tags=["discover"])


@router.get("/boards")
async def get_board_items(
    board: str = Query("tv_hot"),
    page: int = Query(1, ge=1),
    year: Optional[int] = Query(None, ge=1900, le=2030),
    _user: str = Depends(require_auth),
):
    settings = get_settings()
    try:
        if board.startswith("tmdb_"):
            if not settings.tmdb.api_key:
                return {
                    "items": [],
                    "need_tmdb_key": True,
                    "message": "请先在设置中填写 TMDB API Key 以浏览 TMDB 榜单",
                }
            if year:
                items = await fetch_tmdb_by_year(settings.tmdb, board=board, year=year, page=page)
            else:
                items = await fetch_tmdb_list(settings.tmdb, board=board, page=page)
            return {"items": items, "need_tmdb_key": False}
        if year or board == "movie_foreign":
            items = await fetch_douban_recommend(board=board, year=year, page=page)
            return {"items": items, "need_tmdb_key": False}
        items = await fetch_douban_list(board=board, page=page)
        return {"items": items, "need_tmdb_key": False}
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"获取榜单失败: {e}")


@router.get("/search")
async def search_posters(q: str = Query(..., min_length=1), _user: str = Depends(require_auth)):
    settings = get_settings()
    items = await search_media(settings.tmdb, q.strip())
    return {"items": items}


@router.get("/detail")
async def media_detail(
    title: str = Query(..., min_length=1),
    media_type: str = Query("tv"),
    douban_id: str = Query(""),
    tmdb_id: Optional[int] = Query(None),
    _user: str = Depends(require_auth),
):
    settings = get_settings()
    detail = await get_media_detail(
        settings.tmdb,
        title=title.strip(),
        media_type=media_type,
        douban_id=douban_id.strip(),
        tmdb_id=tmdb_id,
    )
    return {"detail": detail}


@router.get("/enrich")
async def enrich_media(
    title: str = Query(..., min_length=1),
    media_type: str = Query("tv"),
    tmdb_id: Optional[int] = Query(None),
    _user: str = Depends(require_auth),
):
    settings = get_settings()
    info = await enrich_with_tmdb(settings.tmdb, title=title, media_type=media_type, tmdb_id=tmdb_id)
    return {"info": info}


@router.get("/image")
async def proxy_image(url: str = Query(..., max_length=4096)):
    try:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").lower()
        configured = urlsplit(get_settings().tmdb.image_base)
        standard = parsed.scheme == "https" and (host == "image.tmdb.org" or host == "doubanio.com" or host.endswith(".doubanio.com")) and parsed.port in (None, 443)
        mirror = (configured.hostname and parsed.scheme in ("http", "https") and
                  (parsed.scheme, parsed.netloc) == (configured.scheme, configured.netloc) and
                  parsed.path.startswith(configured.path.rstrip("/") + "/"))
    except ValueError:
        raise HTTPException(400, "无效的海报地址") from None
    if parsed.username or parsed.password or not (standard or mirror):
        raise HTTPException(400, "不支持的海报来源")
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False, headers=DOUBAN_HEADERS) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            content_type = resp.headers.get("content-type", "image/jpeg")
            if not content_type.lower().startswith("image/") or len(resp.content) > 8 * 1024 * 1024:
                raise ValueError("Invalid image")
            return Response(
                content=resp.content,
                media_type=content_type,
                headers={"Cache-Control": "public, max-age=86400"},
            )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Image proxy error: {e}")
