"""RF-08 y base de RF-10: cadena de delegación y atenuación."""
from decimal import Decimal

import pytest

from warrant.errors import AttenuationError, AuthError
from warrant.identity import TokenIssuer

SCOPES = {"a", "b"}


def root_grant(issuer, **kwargs):
    return issuer.verifier.verify(issuer.issue("cli", "api", SCOPES, **kwargs), "api")


def step(issuer, parent, actor="ag", audience="svc", scopes=frozenset({"a"}), **kwargs):
    return issuer.verifier.verify(issuer.delegate(parent, actor, audience, set(scopes), **kwargs), audience)


def test_chain_keeps_subject_and_order(issuer):
    second = step(issuer, step(issuer, root_grant(issuer), "uno"), "dos")
    assert second.chain == ["cli", "uno", "dos"]


@pytest.mark.parametrize("scopes", [{"c"}, {"a", "c"}, {"a", "b", "c"}])
def test_scope_cannot_grow(issuer, scopes):
    with pytest.raises(AttenuationError):
        step(issuer, root_grant(issuer), scopes=scopes)


def test_scope_cannot_exceed_agent_maximum(issuer):
    with pytest.raises(AttenuationError):
        step(issuer, root_grant(issuer), scopes={"b"}, allowed=frozenset({"a"}))


def test_amount_cap_is_inherited_and_cannot_rise(issuer):
    capped = step(issuer, root_grant(issuer), max_amount=Decimal(10))
    assert step(issuer, capped).max_amount == Decimal(10)
    with pytest.raises(AttenuationError):
        step(issuer, capped, max_amount=Decimal(11))


def test_order_restriction_cannot_change(issuer):
    limited = step(issuer, root_grant(issuer), order_id="P1")
    assert step(issuer, limited).order_id == "P1"
    with pytest.raises(AttenuationError):
        step(issuer, limited, order_id="P2")


def test_lifetime_never_exceeds_parent(issuer):
    parent = root_grant(issuer, ttl=30)
    assert step(issuer, parent, ttl=3600).expires_at == parent.expires_at


def test_depth_limit(issuer):
    grant = root_grant(issuer)
    for actor in ("1", "2", "3"):
        grant = step(issuer, grant, actor)
    with pytest.raises(AttenuationError):
        step(issuer, grant, "4")


def test_audience_is_enforced(issuer):
    with pytest.raises(AuthError):
        issuer.verifier.verify(issuer.issue("cli", "mcp-orders", SCOPES), "agent-gateway")


def test_expired_token_is_rejected():
    now = [1000.0]
    issuer = TokenIssuer(clock=lambda: now[0])
    token = issuer.issue("cli", "api", SCOPES, ttl=60)
    now[0] += 61
    with pytest.raises(AuthError):
        issuer.verifier.verify(token, "api")


@pytest.mark.parametrize("token", ["", "abc", "a.b.c"])
def test_garbage_is_rejected(issuer, token):
    with pytest.raises(AuthError):
        issuer.verifier.verify(token, "api")


def test_other_issuer_signature_is_rejected(issuer):
    with pytest.raises(AuthError):
        issuer.verifier.verify(TokenIssuer().issue("cli", "api", SCOPES), "api")


def test_missing_scope(issuer):
    with pytest.raises(AuthError):
        root_grant(issuer).require("z")


def test_key_file_is_reused(tmp_path):
    first = TokenIssuer.from_file(tmp_path / "k.pem")
    token = first.issue("cli", "api", SCOPES)
    assert TokenIssuer.from_file(tmp_path / "k.pem").verifier.verify(token, "api").subject == "cli"
