from typing import Any, Dict, Optional

from fastapi import Request
from fastapi.templating import Jinja2Templates
from jinja2 import pass_context

from core.config import TEMPLATES_DIR

templates = Jinja2Templates(directory=TEMPLATES_DIR)


@pass_context
def _flask_compat_url_for(
    context: Dict[str, Any],
    name: str,
    /,
    **path_params: Any,
) -> str:
    """
    兼容现有 Jinja2 模板中的 Flask 风格 `url_for('static', filename='...')` 及路由命名，
    统一输出站内相对路径，避免反向代理 HTTPS 下产生 Mixed Content 绝对链接问题。
    """
    request: Optional[Request] = context.get("request")
    if name == "static" and "filename" in path_params and "path" not in path_params:
        path_params["path"] = str(path_params.pop("filename")).lstrip("/")

    if request is not None:
        try:
            return str(request.app.url_path_for(name, **path_params))
        except Exception:
            url = request.url_for(name, **path_params)
            return url.path

    if name == "static":
        rel = str(path_params.get("path") or "").lstrip("/")
        return f"/static/{rel}"
    return f"/{name}"


templates.env.globals["url_for"] = _flask_compat_url_for


def render_template(
    request: Request,
    template_name: str,
    context: Optional[Dict[str, Any]] = None,
    status_code: int = 200,
):
    return templates.TemplateResponse(
        request=request,
        name=template_name,
        context=context or {},
        status_code=status_code,
    )
