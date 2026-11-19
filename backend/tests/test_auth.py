from app.services.auth_service import issue_token, verify_token


def test_auth_token_round_trip():
    token = issue_token("user-1", "openid-1")
    payload = verify_token(token)
    assert payload["sub"] == "user-1"
    assert payload["openid"] == "openid-1"
