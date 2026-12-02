"""Contract checks for shared-document folder breadcrumbs."""
from __future__ import annotations

import re
from pathlib import Path


APP_ROOT = Path(__file__).resolve().parents[2]
SHARES_MODULE = APP_ROOT / "backend" / "document_library_shares.py"


def test_shared_documents_build_org_scoped_breadcrumbs_with_guards():
    source = SHARES_MODULE.read_text(encoding="utf-8")
    helper = re.search(
        r"async def _shared_folder_path\(.*?(?=\n\n@router\.get)",
        source,
        re.DOTALL,
    )
    assert helper, "shared folder breadcrumb helper missing"
    body = helper.group(0)
    assert '"org_id": org_id' in body
    assert '"parent_folder_id": 1' in body
    assert "current[\"id\"] not in seen" in body
    assert "len(parts) < 8" in body
    assert '" / ".join(reversed(parts))' in body


def test_shared_documents_response_keeps_leaf_and_adds_branch():
    source = SHARES_MODULE.read_text(encoding="utf-8")
    route = re.search(
        r'@router\.get\("/shared-with-me"\).*?(?=\n\nasync def _user_has_download_share)',
        source,
        re.DOTALL,
    )
    assert route, "shared-with-me endpoint missing"
    body = route.group(0)
    assert 'row["folder_name"]' in body
    assert 'row["folder_path"]' in body
    assert "_shared_folder_path(" in body