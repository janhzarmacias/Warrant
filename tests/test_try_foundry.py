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
