import os
from functools import wraps
from flask import Blueprint, redirect, render_template, session

settings_bp = Blueprint('settings', __name__)


def _settings_login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if os.getenv('CONSOLE_AUTH_DISABLED', '0') == '1':
            return f(*args, **kwargs)
        if 'logged_in' not in session:
            return redirect('/login')
        return f(*args, **kwargs)
    return wrapper


@settings_bp.route('/settings')
@_settings_login_required
def settings_page():
    return render_template('settings.html')
