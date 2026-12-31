from typing import Optional

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from core import config
from core.logger import logger
from core.templates import render_template

router = APIRouter(tags=["auth"])


@router.get("/login", name="login")
def login_page(request: Request):
    return render_template(request, "login.html")


@router.post("/login", name="login_submit")
def login_submit(
    request: Request,
    username: Optional[str] = Form(default=None),
    password: Optional[str] = Form(default=None),
):
    panel_user, panel_password = config.get_panel_credentials()
    if username == panel_user and password == panel_password:
        request.session["logged_in"] = True
        logger.log_login_attempt(username or "", True)
        dashboard_url = str(request.app.url_path_for("dashboard"))
        return RedirectResponse(url=dashboard_url, status_code=302)

    logger.log_login_attempt(username or "", False)
    return render_template(request, "login.html", {"error": "用户名或密码错误！"})


@router.get("/logout", name="logout")
def logout(request: Request):
    logger.log_logout()
    request.session.pop("logged_in", None)
    login_url = str(request.app.url_path_for("login"))
    return RedirectResponse(url=login_url, status_code=302)
