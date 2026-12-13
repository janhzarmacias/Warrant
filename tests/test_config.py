"""Las cifras del Gateway y de Warrant no pueden divergir."""
import hashlib

import yaml
from conftest import ROOT

from warrant.integrations.gateway import TOOL
from warrant.policy import RefundPolicy


def test_gateway_policy_matches_refund_policy():
    gateway = yaml.safe_load((ROOT / "policies" / "gateway.yaml").read_text(encoding="utf-8"))
    policy = RefundPolicy.load(ROOT / "policies" / "refunds.yaml")
    agent = gateway["agents"]["warrant-refund"]
    limits = {r["then"]: r["when"]["gt"] for r in agent["rules"] if r["when"]["arg"] == "amount"}
    assert limits == {"approval": policy.auto_max, "deny": policy.approval_max}
    assert agent["allowed_tools"] == [TOOL] and gateway["tools"][TOOL]["requires_delegation"]
    assert agent["token_sha256"] == hashlib.sha256(b"demo-token-warrant").hexdigest()
