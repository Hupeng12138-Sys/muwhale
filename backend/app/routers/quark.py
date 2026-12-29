from fastapi import APIRouter, HTTPException, Query
from app.models import MkdirRequest
from app.services.quark_service import QuarkClient
from app.services.settings_service import build_default_save_dir, get_settings
from app.services.transfer_accounts import list_transfer_accounts, resolve_transfer_target

router = APIRouter(prefix="/api/quark", tags=["quark"])


@router.get("/accounts")
async def transfer_accounts():
    return {"items": list_transfer_accounts(get_settings())}


@router.get("/account")
async def check_quark_account(account_id: str = Query("cineflow"), account_token: str = Query("")):
    settings = get_settings()
    try:
        quark = QuarkClient(resolve_transfer_target(settings, account_id, account_token).cookie)
        return await quark.verify_account()
    except Exception as e:
        return {"ok": False, "message": str(e)}


@router.get("/dirs")
async def list_quark_dirs(pdir_fid: str = Query("0"), page: int = Query(1, ge=1, le=1000),
                          account_id: str = Query("cineflow"), account_token: str = Query("")):
    settings = get_settings()
    try:
        target = resolve_transfer_target(settings, account_id, account_token)
        quark = QuarkClient(target.cookie)
        items = await quark.list_dir(pdir_fid=pdir_fid, page=page)
        dirs = [
            {"fid": i["fid"], "file_name": i["file_name"]}
            for i in items
            if i.get("dir")
        ]
        return {"items": dirs, "page": page, "more": len(items) == 100, "account_id": target.account_id}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/mkdir")
async def create_quark_path(req: MkdirRequest):
    settings = get_settings()
    try:
        quark = QuarkClient(resolve_transfer_target(settings, req.account_id, req.account_token).cookie)
        fid, normalized = await quark.ensure_path(req.path)
        return {"ok": True, "fid": fid, "path": normalized}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/suggest-dir")
async def suggest_save_dir(
    title: str = Query(...),
    category: str = Query("tv"),
    year: str = Query(""),
    season: int = Query(1, ge=1),
):
    settings = get_settings()
    return {"save_dir": build_default_save_dir(settings, title=title, category=category, year=year, season=season)}
