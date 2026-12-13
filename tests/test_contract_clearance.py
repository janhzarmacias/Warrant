"""Contrato contra un Clearance REAL (RF-05) con la política de Warrant cargada. Se omite sin él.

Necesita `CLEARANCE_MCP_URL`, `CLEARANCE_TOKEN` (soporte) y `CLEARANCE_TOKEN_SIN_ACCESO`.
"""
import os

import pytest

from warrant.domain import Category
from warrant.integrations.knowledge import ClearanceKnowledge

URL = os.environ.get("CLEARANCE_MCP_URL")
TOKEN = os.environ.get("CLEARANCE_TOKEN")
OUTSIDER = os.environ.get("CLEARANCE_TOKEN_SIN_ACCESO")
pytestmark = pytest.mark.skipif(not (URL and TOKEN and OUTSIDER), reason="sin Clearance")

CATEGORIES = [Category.DAMAGED, Category.LATE, Category.DUPLICATE]


@pytest.mark.parametrize("category", CATEGORIES)
def test_support_gets_cited_rule(category):
    answer = ClearanceKnowledge(URL, TOKEN).ask("sin-uso", category)
    assert not answer.abstained and "POL-WAR-001" in [c.doc_id for c in answer.citations]


@pytest.mark.parametrize("category", CATEGORIES)
def test_role_without_permission_gets_no_rule(category):
    answer = ClearanceKnowledge(URL, OUTSIDER).ask("sin-uso", category)
    assert "POL-WAR-001" not in [c.doc_id for c in answer.citations]
