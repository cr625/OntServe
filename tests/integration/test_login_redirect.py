"""
The login redirect follows a ``next`` target only within the site.
"""

from urllib.parse import quote

import pytest


@pytest.fixture()
def login_user_name(app):
    from web.models import db, User

    with app.app_context():
        user = User(username='redirect-test-user', email='redirect@test.local',
                    password='test-password')
        db.session.add(user)
        db.session.commit()
        user_id = user.id

    yield 'redirect-test-user'

    with app.app_context():
        db.session.delete(db.session.get(User, user_id))
        db.session.commit()


@pytest.mark.integration
@pytest.mark.parametrize(
    ("next_page", "expected"),
    [
        ("/ontology/proethica-core?view=standard", "/ontology/proethica-core?view=standard"),
        ("http://localhost/ontology/proethica-core", "/ontology/proethica-core"),
        ("https://evil.example/", "/"),
        ("//evil.example/", "/"),
        ("/\\evil.example/", "/"),
        ("\\\\evil.example/", "/"),
        ("/\t/evil.example/", "/"),
        ("http://localhost//evil.example/", "/"),
        ("javascript:alert(1)", "/"),
        ("ontology/", "/"),
    ],
)
def test_login_redirects_only_within_the_site(app, login_user_name, next_page, expected):
    response = app.test_client().post(
        "/auth/login?next=" + quote(next_page, safe=""),
        data={"username": login_user_name, "password": "test-password"},
    )
    assert response.status_code == 302
    assert response.location == expected
