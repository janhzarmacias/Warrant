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


def test_project_route_goes_first():
    from try_foundry import routes

    assert routes("https://x.services.ai.azure.com/api/projects/p/") == [
        "https://x.services.ai.azure.com/api/projects/p/openai/v1", "https://x.services.ai.azure.com/openai/v1"]
    assert routes("https://x.openai.azure.com") == ["https://x.openai.azure.com/openai/v1"]


def fake_foundry(monkeypatch, accepts):
    """`accepts(petición)` decide qué combinación responde; las demás dan 401."""
    import httpx
    import try_foundry

    from warrant.llm import ChatModel

    def handler(request):
        if not accepts(request):
            return httpx.Response(401, json={"error": {"message": "Principal does not have access"}})
        if request.url.path.endswith("/responses"):
            return httpx.Response(200, json={"output": [{"type": "reasoning"}, {"type": "message", "content": [
                {"type": "output_text", "text": '{"ok": true}'}]}], "usage": {"input_tokens": 5, "output_tokens": 2}})
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": true}'}}]})

    def build(url, **options):
        client = httpx.Client(base_url=url + "/", transport=httpx.MockTransport(handler))
        return ChatModel(url, options.pop("api_key"), options.pop("name"), client=client, **options)

    monkeypatch.setattr(try_foundry, "ChatModel", build)
    return try_foundry.connect


@pytest.mark.parametrize("accepts,api,in_project", [
    (lambda r: "/api/projects/" in r.url.path, "chat", True),
    (lambda r: r.url.path.endswith("/api/projects/p/openai/v1/responses"), "responses", True),
    (lambda r: r.url.path == "/openai/v1/chat/completions", "chat", False),
    (lambda r: r.headers["authorization"] == "Bearer segundo", "chat", True),
])
def test_connects_by_whatever_answers(monkeypatch, accepts, api, in_project):
    from warrant.llm import metered

    connect = fake_foundry(monkeypatch, accepts)
    credentials = [{"api_key": "", "token": lambda: "primero"}, {"api_key": "", "token": lambda: "segundo"}]
    model = connect("https://x.services.ai.azure.com/api/projects/p", "n", credentials)
    assert model.api == api and ("/api/projects/" in str(model.client.base_url)) is in_project
    with metered() as used:
        assert model.json("s", "u", {"ok": {"type": "boolean"}}) == {"ok": True}
    assert used.failures == 0 and (api != "responses" or used.input_tokens == 5)


def test_when_nothing_answers_it_lists_every_attempt(monkeypatch):
    connect = fake_foundry(monkeypatch, lambda _: False)
    with pytest.raises(SystemExit) as raised:
        connect("https://x.services.ai.azure.com/api/projects/p", "n", [{"api_key": "k"}])
    message = str(raised.value)
    assert message.count("Principal does not have access") == 4 and "proyecto · responses" in message
