from typing import Optional

from fastapi import APIRouter, Depends, Request

from core.security import require_page_auth
from core.templates import render_template
from services import console_state

router = APIRouter(dependencies=[Depends(require_page_auth)], tags=["pages"])


@router.get("/", name="dashboard")
def dashboard(request: Request):
    return render_template(request, "dashboard.html")


@router.get("/plugins", name="plugins_page")
def plugins_page(request: Request):
    return render_template(request, "plugins.html")


@router.get("/logs", name="logs_page")
def logs_page(request: Request):
    return render_template(request, "logs.html")


@router.get("/files", name="files_page")
def files_page(request: Request):
    return render_template(request, "files.html")


@router.get("/maps", name="maps_page")
def maps_page(request: Request):
    return render_template(request, "maps.html")


@router.get("/settings", name="settings_page")
def settings_page(request: Request):
    return render_template(request, "settings.html")


def _render_console(request: Request, instance_key: Optional[str] = None):
    with console_state.STATE_LOCK:
        state = console_state.load_state()
        console_state.sync_with_real_server(state, query_live=False)
        keys = list(state["instances"].keys())
        default_key = keys[0] if keys else ""
        query_inst = request.query_params.get("instance")
        if instance_key and instance_key in state["instances"]:
            selected_key = instance_key
        elif query_inst and query_inst in state["instances"]:
            selected_key = query_inst
        else:
            selected_key = default_key
        console_state.save_state(state)
    return render_template(request, "console.html", {"initial_instance": selected_key})


@router.get("/console", name="console_page")
def console_page(request: Request):
    return _render_console(request, instance_key=None)


@router.get("/console/{instance_key}", name="console_instance_page")
def console_instance_page(request: Request, instance_key: str):
    return _render_console(request, instance_key=instance_key)
