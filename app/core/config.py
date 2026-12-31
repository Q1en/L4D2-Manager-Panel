import os

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SECRET_KEY: str = os.getenv("SECRET_KEY") or os.urandom(24).hex()
SESSION_COOKIE_NAME: str = os.getenv("SESSION_COOKIE_NAME", "l4d2_panel_session")

PANEL_USER: str = os.getenv("PANEL_USER", "admin")
PANEL_PASSWORD: str = os.getenv("PANEL_PASSWORD", "password")

SERVER_ROOT: str = os.getenv("SERVER_ROOT", "/home/steam/l4d2server")
STEAMCMD_DIR: str = os.getenv("STEAMCMD_DIR", "/home/steam/steamcmd")

LOGS_DIR: str = os.path.join(BASE_DIR, "logs")
SCRIPT_PATH: str = os.path.join(BASE_DIR, "L4D2_Manager_API.sh")
PLUGIN_SOURCE_DIR: str = os.path.join(BASE_DIR, "Available_Plugins")
INSTALLER_DIR: str = os.path.join(BASE_DIR, "SourceMod_Installers")
TEMPLATES_DIR: str = os.path.join(BASE_DIR, "templates")
STATIC_DIR: str = os.path.join(BASE_DIR, "static")


def get_panel_credentials() -> tuple[str, str]:
    """动态读取面板管理员账号密码（支持测试环境通过环境变量或模块属性覆盖）。"""
    user = os.getenv("PANEL_USER", PANEL_USER)
    password = os.getenv("PANEL_PASSWORD", PANEL_PASSWORD)
    return user, password
