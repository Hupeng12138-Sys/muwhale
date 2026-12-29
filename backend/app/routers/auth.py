from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from app.services.auth_service import (
    TOKEN_TTL_SECONDS, authenticate_user, principal_from_token, require_principal,
    request_token, update_credentials,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])
IMAGE_COOKIE_PATH = "/api/discover/image"


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(max_length=128)
    new_username: str = Field("", max_length=64)
    new_password: str = Field("", max_length=128)


def image_cookie(response, request, token):
    # Image elements cannot add the API Bearer header. This cookie is scoped
    # solely to the image route, never used for settings or other API writes.
    response.set_cookie("qp_token", token, path=IMAGE_COOKIE_PATH, httponly=True,
                        secure=request.url.scheme == "https", samesite="strict", max_age=TOKEN_TTL_SECONDS)
    response.headers["Cache-Control"] = "no-store"


@router.get("/status")
async def auth_status(request: Request, response: Response):
    token = request_token(request)
    user = principal_from_token(token)
    response.headers["Cache-Control"] = "no-store"
    if user:
        image_cookie(response, request, token)
    else:
        response.delete_cookie("qp_token", path=IMAGE_COOKIE_PATH)
    return {"enabled": True, "authenticated": bool(user), "username": user["username"] if user else "",
            "role": user["role"] if user else "user", "permissions": user["permissions"] if user else [],
            "id": user["id"] if user else "", "is_owner": bool(user and user["is_owner"]),
            "is_default_password": bool(user and user["is_default_password"])}


@router.post("/login")
async def login(req: LoginRequest, request: Request, response: Response):
    ok, token = authenticate_user(req.username, req.password)
    if not ok:
        raise HTTPException(401, token)
    user = principal_from_token(token)
    image_cookie(response, request, token)
    return {"ok": True, "token": token, **user}


@router.post("/logout")
async def logout(response: Response, _user=Depends(require_principal)):
    response.delete_cookie("qp_token", path=IMAGE_COOKIE_PATH)
    response.headers["Cache-Control"] = "no-store"
    return {"ok": True}


@router.post("/change-password")
async def change_password(req: ChangePasswordRequest, request: Request, response: Response, user=Depends(require_principal)):
    ok, msg, token = update_credentials(req.current_password, req.new_username, req.new_password, user)
    if not ok:
        raise HTTPException(400, msg)
    principal = principal_from_token(token)
    image_cookie(response, request, token)
    return {"ok": True, "message": msg, "token": token, **principal}
