"""CRM-TASK-111 tests for the workbench login token and its three settings."""

import logging
import uuid

import pytest
from jose import jwt

from app.config import Settings, settings
from app.services import workbench_link_service
from app.services.workbench_link_service import WorkbenchNotConfiguredError

URL = "https://workbench.example.test:8443"
TENANT = "acuven-demo"
SECRET = "test-only-login-secret-ü"
USER_ID = "3f1c2a9e-0000-4000-8000-000000000001"
CONV_REF = "conv-42"


def _configure(monkeypatch, url=URL, tenant=TENANT, secret=SECRET):
    monkeypatch.setattr(settings, "workbench_url", url)
    monkeypatch.setattr(settings, "workbench_tenant", tenant)
    monkeypatch.setattr(settings, "chatbot_login_secret", secret)


def _token(link: str) -> str:
    prefix = f"{URL}/workbench/#crm="
    assert link.startswith(prefix)
    return link[len(prefix) :]


def _decode(token: str) -> dict:
    return jwt.decode(
        token,
        SECRET.encode("utf-8"),
        algorithms=["HS256"],
        audience="acuven-workbench",
        issuer="crm",
    )


def _settings_with_url(value: str) -> Settings:
    return Settings(_env_file=None, workbench_url=value)


# AC2: decoded with the same key (UTF-8 bytes) and aud, every claim is present
# and has the specified value.
def test_token_decodes_with_same_key_and_carries_all_claims(monkeypatch):
    _configure(monkeypatch)

    claims = _decode(_token(workbench_link_service.build_link(USER_ID, CONV_REF)))

    assert set(claims) == {"iss", "aud", "sub", "ten", "conv", "iat", "exp", "jti"}
    assert claims["iss"] == "crm"
    assert claims["aud"] == "acuven-workbench"
    assert claims["sub"] == USER_ID
    assert claims["ten"] == TENANT
    assert claims["conv"] == CONV_REF
    assert isinstance(claims["iat"], int)
    assert isinstance(claims["exp"], int)
    assert str(uuid.UUID(claims["jti"])) == claims["jti"]


# AC2: HS256 with kid "current" in the header.
def test_token_header_has_hs256_and_kid_current(monkeypatch):
    _configure(monkeypatch)

    header = jwt.get_unverified_header(_token(workbench_link_service.build_link(USER_ID, CONV_REF)))

    assert header["alg"] == "HS256"
    assert header["kid"] == "current"


# AC2: an empty conversation ref leaves the conv claim out.
@pytest.mark.parametrize("conversation_ref", [None, ""])
def test_no_conv_claim_when_conversation_ref_empty(monkeypatch, conversation_ref):
    _configure(monkeypatch)

    claims = _decode(_token(workbench_link_service.build_link(USER_ID, conversation_ref)))

    assert "conv" not in claims


# AC2: exp is iat plus 60 seconds.
def test_exp_is_iat_plus_60_seconds(monkeypatch):
    _configure(monkeypatch)

    claims = _decode(_token(workbench_link_service.build_link(USER_ID, CONV_REF)))

    assert claims["exp"] - claims["iat"] == 60


# AC2: every token gets a fresh random jti.
def test_two_tokens_have_different_jti(monkeypatch):
    _configure(monkeypatch)

    first = _decode(_token(workbench_link_service.build_link(USER_ID, CONV_REF)))
    second = _decode(_token(workbench_link_service.build_link(USER_ID, CONV_REF)))

    assert first["jti"] != second["jti"]


# AC2: the link is the workbench address + /workbench/#crm= + the token.
def test_link_shape(monkeypatch):
    _configure(monkeypatch)

    link = workbench_link_service.build_link(USER_ID, CONV_REF)

    assert link.startswith(f"{URL}/workbench/#crm=")
    token = _token(link)
    assert token.count(".") == 2
    assert "#" not in token and "/" not in token


# AC3: build_link raises when not configured.
def test_build_link_raises_when_not_configured(monkeypatch):
    _configure(monkeypatch, url="")

    with pytest.raises(WorkbenchNotConfiguredError):
        workbench_link_service.build_link(USER_ID, CONV_REF)


# AC3: neither the token nor the URL (nor the secret) is logged.
def test_build_link_logs_nothing(monkeypatch, caplog):
    _configure(monkeypatch)
    caplog.set_level(logging.DEBUG)

    link = workbench_link_service.build_link(USER_ID, CONV_REF)

    token = _token(link)
    for record in caplog.records:
        message = record.getMessage()
        assert token not in message
        assert URL not in message
        assert SECRET not in message


# AC2: is_configured is true when all three settings are set.
def test_is_configured_when_all_three_set(monkeypatch):
    _configure(monkeypatch)

    assert workbench_link_service.is_configured() is True


# AC2: is_configured is false when any one of the three is missing.
@pytest.mark.parametrize("missing", ["url", "tenant", "secret"])
def test_is_configured_false_when_one_missing(monkeypatch, missing):
    _configure(monkeypatch, **{missing: ""})

    assert workbench_link_service.is_configured() is False


# AC1: the three settings default to empty strings.
def test_three_settings_default_to_empty():
    fields = Settings.model_fields

    assert fields["workbench_url"].default == ""
    assert fields["workbench_tenant"].default == ""
    assert fields["chatbot_login_secret"].default == ""


# AC1: a trailing slash is stripped and the address is kept, with no ERROR.
def test_validator_strips_trailing_slash(caplog):
    caplog.set_level(logging.ERROR, logger="app.config")

    built = _settings_with_url("https://workbench.example.test:8443/")

    assert built.workbench_url == "https://workbench.example.test:8443"
    assert [r for r in caplog.records if r.levelno >= logging.ERROR] == []


# AC1: an address with a path is replaced by an empty string and logs one
# ERROR, once at construction; later reads log nothing more.
def test_validator_rejects_path_and_logs_once(caplog):
    caplog.set_level(logging.ERROR, logger="app.config")

    built = _settings_with_url("https://workbench.example.test/app")

    assert built.workbench_url == ""
    errors = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert len(errors) == 1
    assert "workbench.example.test" not in errors[0].getMessage()

    caplog.clear()
    assert built.workbench_url == ""
    assert built.workbench_url == ""
    assert caplog.records == []


# AC1: an ftp address is replaced by an empty string and logs one ERROR.
def test_validator_rejects_ftp(caplog):
    caplog.set_level(logging.ERROR, logger="app.config")

    built = _settings_with_url("ftp://workbench.example.test")

    assert built.workbench_url == ""
    assert len([r for r in caplog.records if r.levelno >= logging.ERROR]) == 1


# AC1: an empty address stays empty (not configured) without an ERROR.
def test_validator_keeps_empty_without_error(caplog):
    caplog.set_level(logging.ERROR, logger="app.config")

    built = _settings_with_url("")

    assert built.workbench_url == ""
    assert [r for r in caplog.records if r.levelno >= logging.ERROR] == []
