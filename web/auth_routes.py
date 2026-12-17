"""
Authentication routes for OntServe web application.

Handles login, logout, and user profile pages.
"""

from datetime import datetime, timezone
from urllib.parse import urlsplit

from flask import Blueprint, render_template, request, flash, redirect, url_for, current_app
from flask_login import login_required, current_user, login_user, logout_user
from sqlalchemy import select

from web.models import db, User

auth_bp = Blueprint('auth', __name__)


def _local_redirect_path(target):
    """Return the path and query of a same-site redirect target, or None.

    Accepts a relative path or an absolute URL on this host. Browsers read a
    backslash as a slash and drop tabs and newlines, so ``/\\evil.com`` and
    ``/\\t/evil.com`` would otherwise reach another site as ``//evil.com``.
    """
    if not target or any(ord(char) < 32 or ord(char) == 127 for char in target):
        return None
    try:
        parts = urlsplit(target.replace('\\', '/'))
    except ValueError:
        return None
    if (parts.scheme or parts.netloc) and (
        parts.scheme not in ('http', 'https') or parts.netloc != request.host
    ):
        return None
    if not parts.path.startswith('/') or parts.path.startswith('//'):
        return None
    return parts.path + ('?' + parts.query if parts.query else '')


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    """User login."""
    if current_user.is_authenticated:
        return redirect(url_for('main.index'))

    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        remember = bool(request.form.get('remember'))

        if not username or not password:
            flash('Please enter both username and password', 'error')
            return render_template('auth/login.html')

        stmt = select(User).where(User.username == username)
        user = db.session.execute(stmt).scalar_one_or_none()

        if user and user.check_password(password) and user.is_active:
            login_user(user, remember=remember)

            # Update last login with timezone-aware datetime
            user.last_login = datetime.now(timezone.utc)
            db.session.commit()

            current_app.logger.info(f"User {username} logged in successfully")

            next_page = _local_redirect_path(request.args.get('next') or request.form.get('next'))
            return redirect(next_page or url_for('main.index'))
        else:
            current_app.logger.warning(f"Failed login attempt for username: {username}")
            flash('Invalid username or password', 'error')

    return render_template('auth/login.html')


@auth_bp.route('/logout')
@login_required
def logout():
    """User logout."""
    username = current_user.username if current_user.is_authenticated else 'Unknown'
    logout_user()
    current_app.logger.info(f"User {username} logged out")
    flash('You have been logged out', 'info')
    return redirect(url_for('auth.login'))


@auth_bp.route('/profile')
@login_required
def profile():
    """User profile page."""
    return render_template('auth/profile.html', user=current_user)


@auth_bp.route('/check')
def check():
    """204 with an empty body for a signed-in user, 401 otherwise, never a
    redirect. nginx asks this address with auth_request before it serves a
    static site that requires a login."""
    response = current_app.response_class(status=204 if current_user.is_authenticated else 401)
    response.headers['Cache-Control'] = 'no-store'
    return response
