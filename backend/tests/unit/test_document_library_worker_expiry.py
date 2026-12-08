"""Offline regressions for worker-certification expiry in Document Library."""
from __future__ import annotations

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch


BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))


def _load_document_library():
    stubs = {
        "auth": types.SimpleNamespace(get_current_user=lambda: None),
        "db": types.SimpleNamespace(db=None),
        "missing_file_response": types.SimpleNamespace(
            missing_file_response=lambda: None,
        ),
        "models": types.SimpleNamespace(new_id=lambda: "new-id", now_iso=lambda: "now"),
        "permissions": types.SimpleNamespace(
            require_module=lambda *args: lambda: None,
            require_permission=lambda *args: lambda: None,
        ),
        "permissions_scope": types.SimpleNamespace(scope_filter=lambda *args: {}),
    }
    spec = importlib.util.spec_from_file_location(
        "document_library_worker_expiry_test", BACKEND / "document_library.py",
    )
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, stubs):
        spec.loader.exec_module(module)
    return module


document_library = _load_document_library()


class Cursor:
    def __init__(self, rows):
        self.rows = list(rows)

    def sort(self, *_args, **_kwargs):
        return self

    def limit(self, *_args, **_kwargs):
        return self

    async def to_list(self, length=None):
        return self.rows if length is None else self.rows[:length]

    def __aiter__(self):
        self._iter = iter(self.rows)
        return self

    async def __anext__(self):
        try:
            return next(self._iter)
        except StopIteration:
            raise StopAsyncIteration


class Files:
    def __init__(self, rows):
        self.rows = rows

    async def update_many(self, *_args, **_kwargs):
        return None

    def find(self, query, *_args, **_kwargs):
        rows = [
            row for row in self.rows
            if row.get("org_id") == query.get("org_id")
            and row.get("deleted_at") is None
            and ("folder_id" not in query or row.get("folder_id") == query["folder_id"])
        ]
        return Cursor(rows)


class Certifications:
    def __init__(self, rows):
        self.rows = rows
        self.queries = []

    def find(self, query, *_args, **_kwargs):
        self.queries.append(query)
        file_ids = query["doc_file_id"]["$in"]
        rows = [
            row for row in self.rows
            if row.get("org_id") == query.get("org_id")
            and row.get("deleted_at") is None
            and row.get("doc_file_id") in file_ids
        ]
        return Cursor(rows)


class Folders:
    def __init__(self, rows):
        self.rows = rows

    def find(self, query, *_args, **_kwargs):
        folder_ids = query.get("id", {}).get("$in", [])
        return Cursor([
            row for row in self.rows
            if row.get("org_id") == query.get("org_id")
            and row.get("id") in folder_ids
        ])


def _file(file_id, worker_id, **kwargs):
    return {
        "id": file_id,
        "org_id": "org-a",
        "folder_id": "folder-a",
        "filename": f"{file_id}.pdf",
        "uploaded_via": "worker_certification",
        "worker_id": worker_id,
        "deleted_at": None,
        **kwargs,
    }


def _cert(file_id, worker_id, expiry, **kwargs):
    return {
        "org_id": "org-a",
        "doc_file_id": file_id,
        "worker_id": worker_id,
        "expiry_date": expiry,
        "deleted_at": None,
        **kwargs,
    }


class WorkerExpiryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.files = [_file("file-a", "worker-a")]
        self.certs = [_cert("file-a", "worker-a", "2027-05-01")]
        document_library.db = types.SimpleNamespace(
            doc_files=Files(self.files),
            doc_folders=Folders([{
                "id": "folder-a", "org_id": "org-a", "name": "Certs",
                "parent_folder_id": None,
            }]),
            worker_certifications=Certifications(self.certs),
        )
        document_library._resolve_folder = AsyncMock(
            return_value={"shared_reference": True},
        )
        self.user = {"id": "user-a", "org_id": "org-a", "role": "admin"}

    async def list_files(self):
        categories = types.ModuleType("document_categories")

        async def category_visible(*_args):
            return True

        categories.category_visible = category_visible
        with patch.dict(sys.modules, {"document_categories": categories}):
            return await document_library.list_files("folder-a", self.user)

    async def test_list_rereads_linked_expiry_after_update_and_clear(self):
        self.assertEqual((await self.list_files())[0]["expiry_date"], "2027-05-01")

        self.certs[0]["expiry_date"] = "2028-06-02"
        self.assertEqual((await self.list_files())[0]["expiry_date"], "2028-06-02")

        self.certs[0]["expiry_date"] = None
        self.assertIsNone((await self.list_files())[0]["expiry_date"])
        self.assertNotIn("expiry_date", self.files[0])

    async def test_search_uses_earliest_linked_date_without_overriding_file_date(self):
        self.files.append(_file("file-b", "worker-b", expiry_date="2030-01-01"))
        self.certs.extend([
            _cert("file-a", "worker-a", "2028-01-01"),
            _cert("file-b", "worker-b", "2025-01-01"),
        ])

        result = await document_library.search(q="file", user=self.user)
        by_id = {row["id"]: row for row in result["results"]}

        self.assertEqual(by_id["file-a"]["expiry_date"], "2027-05-01")
        self.assertEqual(by_id["file-b"]["expiry_date"], "2030-01-01")

    async def test_list_does_not_cross_worker_org_or_deleted_certifications(self):
        self.certs[:] = [
            _cert("file-a", "worker-b", "2027-01-01"),
            _cert("file-a", "worker-a", "2026-01-01", org_id="org-b"),
            _cert("file-a", "worker-a", "2025-01-01", deleted_at="deleted"),
        ]

        self.assertIsNone((await self.list_files())[0]["expiry_date"])

    async def test_non_worker_uploads_are_not_enriched(self):
        self.files[0]["uploaded_via"] = "document_library"

        self.assertIsNone((await self.list_files())[0]["expiry_date"])
        self.assertEqual(document_library.db.worker_certifications.queries, [])


if __name__ == "__main__":
    unittest.main()