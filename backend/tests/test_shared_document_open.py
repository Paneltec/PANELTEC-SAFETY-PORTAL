"""Authorization and response checks for opening shared documents."""
from __future__ import annotations

import asyncio
import importlib.util
import sys
import types
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call

import pytest
from fastapi import HTTPException


BACKEND_ROOT = Path(__file__).resolve().parents[1]
SHARES_MODULE = BACKEND_ROOT / "document_library_shares.py"


@pytest.fixture
def shares_module(monkeypatch):
    monkeypatch.syspath_prepend(str(BACKEND_ROOT))

    auth = types.ModuleType("auth")
    auth.get_current_user = lambda: None
    database = types.ModuleType("db")
    database.db = SimpleNamespace(
        doc_shares=SimpleNamespace(count_documents=AsyncMock(), find=Mock()),
        doc_files=SimpleNamespace(find_one=AsyncMock()),
    )
    models = types.ModuleType("models")
    models.new_id = lambda: "new-id"
    models.now_iso = lambda: "now"
    permissions = types.ModuleType("permissions")
    permissions.require_module = lambda _name: lambda: None
    permissions.can = AsyncMock(return_value=True)
    monkeypatch.setitem(sys.modules, "auth", auth)
    monkeypatch.setitem(sys.modules, "db", database)
    monkeypatch.setitem(sys.modules, "models", models)
    monkeypatch.setitem(sys.modules, "permissions", permissions)

    module_name = f"document_library_shares_test_{id(monkeypatch)}"
    spec = importlib.util.spec_from_file_location(module_name, SHARES_MODULE)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, module_name, module)
    spec.loader.exec_module(module)
    return module


def _file_doc():
    return {
        "id": "file-1",
        "org_id": "org-1",
        "folder_id": "folder-1",
        "stored_name": "stored.pdf",
        "filename": "12abcdef1234-Safety Report.pdf",
        "mime": "application/pdf",
    }


def test_shared_list_requires_documents_view_permission(shares_module):
    shares_module.can.side_effect = lambda _user, _resource, action: action != "view"
    shares_module.db.doc_shares.find.return_value = SimpleNamespace(
        to_list=AsyncMock(return_value=[]),
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(shares_module.shared_with_me(
            {"id": "user-1", "org_id": "org-1", "role_id": "worker"},
        ))

    assert error.value.status_code == 403
    assert "documents.view" in error.value.detail
    shares_module.db.doc_shares.find.assert_not_called()


def test_shared_list_exposes_effective_open_permission(shares_module):
    class Cursor:
        def __init__(self, rows):
            self.rows = rows

        async def to_list(self, _limit):
            return self.rows

        def __aiter__(self):
            async def iterate():
                for row in self.rows:
                    yield row
            return iterate()

    async def can(_user, _resource, action):
        return action != "open"

    shares_module.can.side_effect = can
    share = {"file_id": "file-1", "permission": "view", "created_at": "now"}
    file_doc = {**_file_doc(), "folder_id": None}
    shares_module.db.doc_shares.find.return_value = Cursor([share])
    shares_module.db.doc_files.find = Mock(return_value=Cursor([file_doc]))
    shares_module._serialise_file = lambda _doc: {"id": "file-1", "filename": "Safety Report.pdf"}

    rows = asyncio.run(shares_module.shared_with_me(
        {"id": "user-1", "org_id": "org-1", "role_id": "worker"},
    ))

    assert len(rows) == 1
    assert rows[0]["can_open"] is False


@pytest.mark.parametrize("route_name,denied_action", [
    ("shared_open", "view"),
    ("shared_open", "open"),
    ("shared_download", "view"),
    ("shared_download", "open"),
])
def test_file_bytes_require_view_and_open_permissions(
    shares_module, monkeypatch, route_name, denied_action,
):
    async def can(_user, _resource, action):
        return action != denied_action

    shares_module.can.side_effect = can
    shares_module.db.doc_shares.count_documents = AsyncMock(return_value=1)
    shares_module.db.doc_files.find_one = AsyncMock(return_value=_file_doc())
    read_upload = AsyncMock(return_value=(b"pdf bytes", "application/pdf"))
    monkeypatch.setitem(sys.modules, "uploads_storage", SimpleNamespace(read_upload=read_upload))

    with pytest.raises(HTTPException) as error:
        asyncio.run(getattr(shares_module, route_name)(
            "file-1", {"id": "user-1", "org_id": "org-1", "role_id": "worker"},
        ))

    assert error.value.status_code == 403
    assert f"documents.{denied_action}" in error.value.detail
    shares_module.db.doc_shares.count_documents.assert_not_awaited()
    read_upload.assert_not_awaited()


def test_open_allows_active_view_share_and_returns_inline_bytes(shares_module, monkeypatch):
    db = shares_module.db
    db.doc_shares.count_documents = AsyncMock(return_value=1)
    db.doc_files.find_one = AsyncMock(return_value=_file_doc())
    read_upload = AsyncMock(return_value=(b"pdf bytes", "application/pdf"))
    monkeypatch.setitem(sys.modules, "uploads_storage", SimpleNamespace(read_upload=read_upload))

    response = asyncio.run(shares_module.shared_open(
        "file-1", {"id": "user-1", "org_id": "org-1", "role_id": "worker"},
    ))

    assert response.status_code == 200
    assert response.body == b"pdf bytes"
    assert response.media_type == "application/pdf"
    assert response.headers["content-disposition"] == "inline; filename*=UTF-8''Safety%20Report.pdf"
    assert response.headers["cache-control"] == "private, no-store"
    assert db.doc_shares.count_documents.await_args.args[0] == {
        "org_id": "org-1",
        "revoked_at": None,
        "$or": [
            {"target_type": "all_workers"},
            {"target_type": "user", "target_id": "user-1"},
        ],
        "file_id": "file-1",
    }
    assert db.doc_files.find_one.await_args.args[0] == {
        "id": "file-1", "org_id": "org-1", "deleted_at": None,
    }
    assert shares_module.can.await_args_list == [
        call({"id": "user-1", "org_id": "org-1", "role_id": "worker"}, "documents", "view"),
        call({"id": "user-1", "org_id": "org-1", "role_id": "worker"}, "documents", "open"),
    ]


def test_download_allows_open_permission_and_download_share(shares_module, monkeypatch):
    db = shares_module.db
    db.doc_shares.count_documents = AsyncMock(return_value=1)
    db.doc_files.find_one = AsyncMock(return_value=_file_doc())
    read_upload = AsyncMock(return_value=(b"pdf bytes", "application/pdf"))
    monkeypatch.setitem(sys.modules, "uploads_storage", SimpleNamespace(read_upload=read_upload))

    response = asyncio.run(shares_module.shared_download(
        "file-1", {"id": "user-1", "org_id": "org-1", "role_id": "worker"},
    ))

    assert response.status_code == 200
    assert read_upload.await_count == 1
    assert shares_module.can.await_args_list == [
        call({"id": "user-1", "org_id": "org-1", "role_id": "worker"}, "documents", "view"),
        call({"id": "user-1", "org_id": "org-1", "role_id": "worker"}, "documents", "open"),
    ]


def test_open_rejects_users_without_active_share(shares_module, monkeypatch):
    db = shares_module.db
    db.doc_shares.count_documents = AsyncMock(return_value=0)
    db.doc_files.find_one = AsyncMock()
    read_upload = AsyncMock()
    monkeypatch.setitem(sys.modules, "uploads_storage", SimpleNamespace(read_upload=read_upload))

    with pytest.raises(HTTPException) as error:
        asyncio.run(shares_module.shared_open(
            "file-1", {"id": "user-1", "org_id": "org-1", "role_id": "worker"},
        ))

    assert error.value.status_code == 403
    db.doc_files.find_one.assert_not_awaited()
    read_upload.assert_not_awaited()


def test_open_rejects_missing_or_cross_org_file(shares_module, monkeypatch):
    db = shares_module.db
    db.doc_shares.count_documents = AsyncMock(return_value=1)
    db.doc_files.find_one = AsyncMock(return_value=None)
    read_upload = AsyncMock()
    monkeypatch.setitem(sys.modules, "uploads_storage", SimpleNamespace(read_upload=read_upload))

    with pytest.raises(HTTPException) as error:
        asyncio.run(shares_module.shared_open(
            "file-1", {"id": "user-1", "org_id": "org-1", "role_id": "worker"},
        ))

    assert error.value.status_code == 404
    assert db.doc_files.find_one.await_args.args[0]["org_id"] == "org-1"
    read_upload.assert_not_awaited()


def test_open_reports_missing_file_bytes(shares_module, monkeypatch):
    db = shares_module.db
    db.doc_shares.count_documents = AsyncMock(return_value=1)
    db.doc_files.find_one = AsyncMock(return_value=_file_doc())
    read_upload = AsyncMock(return_value=None)
    monkeypatch.setitem(sys.modules, "uploads_storage", SimpleNamespace(read_upload=read_upload))

    with pytest.raises(HTTPException) as error:
        asyncio.run(shares_module.shared_open(
            "file-1", {"id": "user-1", "org_id": "org-1", "role_id": "worker"},
        ))

    assert error.value.status_code == 410


def test_open_reports_storage_errors(shares_module, monkeypatch):
    db = shares_module.db
    db.doc_shares.count_documents = AsyncMock(return_value=1)
    db.doc_files.find_one = AsyncMock(return_value=_file_doc())
    read_upload = AsyncMock(side_effect=OSError("storage offline"))
    monkeypatch.setitem(sys.modules, "uploads_storage", SimpleNamespace(read_upload=read_upload))

    with pytest.raises(HTTPException) as error:
        asyncio.run(shares_module.shared_open(
            "file-1", {"id": "user-1", "org_id": "org-1", "role_id": "worker"},
        ))

    assert error.value.status_code == 503


def test_download_permission_remains_stricter_than_view_permission(shares_module):
    db = shares_module.db
    db.doc_shares.count_documents = AsyncMock(return_value=0)

    allowed = asyncio.run(shares_module._user_has_download_share(
        {"id": "user-1", "org_id": "org-1", "role_id": "worker"}, "file-1",
    ))

    assert not allowed
    assert db.doc_shares.count_documents.await_args.args[0]["permission"] == "download"