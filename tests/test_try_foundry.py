"""El token de inicio de sesión solo puede ir a un recurso de Azure."""
import sys

import pytest
from conftest import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
from try_foundry import base_url  # noqa: E402


@pytest.mark.parametrize("address", [
    "https://x.openai.azure.com", "https://x.openai.azure.com/openai/v1/",
    "https://x.services.ai.azure.com/api/projects/p"])
def test_azure_addresses_are_normalized(address):
    assert base_url(address) == f"https://{address.split('/')[2]}/openai/v1"


@pytest.mark.parametrize("address", [
    "http://x.openai.azure.com", "https://evil.example.com", "https://openai.azure.com.evil.io", "x"])
def test_other_addresses_are_refused(address):
    with pytest.raises(SystemExit):
        base_url(address)


@pytest.mark.parametrize("accepted", ["primero", "segundo"])
def test_uses_the_scope_the_resource_accepts(monkeypatch, accepted):
    import httpx
    import try_foundry

    from warrant.llm import ChatModel

    def handler(request):
        if request.headers["authorization"] != f"Bearer {accepted}":
            return httpx.Response(401, json={"error": {"message": "audience is incorrect"}})
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": true}'}}]})

    def build(url, key, name, timeout, token):
        client = httpx.Client(base_url="http://m/v1/", transport=httpx.MockTransport(handler))
        return ChatModel(url, key, name, client=client, token=token)

    monkeypatch.setattr(try_foundry, "ChatModel", build)
    model = try_foundry.signed_in_model("u", "n", [lambda: "primero", lambda: "segundo"])
    assert model.json("s", "u", {"ok": {"type": "boolean"}}) == {"ok": True}


def test_rejection_shows_the_reason_given_by_azure():
    import httpx
    from try_foundry import preflight

    from warrant.llm import ChatModel

    client = httpx.Client(base_url="http://m/v1/", transport=httpx.MockTransport(
        lambda _: httpx.Response(401, json={"error": {"message": "lacks the required data action"}})))
    with pytest.raises(SystemExit, match="lacks the required data action"):
        preflight(ChatModel("http://m/v1", "k", "n", client=client))
