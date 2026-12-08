"""Offline regressions for mobile worker-profile identity and certifications."""
from __future__ import annotations

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch


BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))


def _load_module(name: str, filename: str, stubs: dict[str, object]):
    spec = importlib.util.spec_from_file_location(name, BACKEND / filename)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, stubs):
        spec.loader.exec_module(module)
    return module


def _dependency_stubs():
    def dependency(*_args, **_kwargs):
        return lambda: None

    return {
        "auth": types.SimpleNamespace(get_current_user=lambda: None),
        "db": types.SimpleNamespace(db=None),
        "models": types.SimpleNamespace(new_id=lambda: "new-id", now_iso=lambda: "now"),
        "permissions": types.SimpleNamespace(
            require_permission=dependency,
            resolve_team_scope=dependency,
            require_module=dependency,
        ),
        "permissions_scope": types.SimpleNamespace(
            scope_filter=lambda *_args, **_kwargs: {},
            can_access_record=lambda *_args, **_kwargs: True,
            require_scoped_access=dependency,
        ),
        "document_library": types.SimpleNamespace(
            MAX_FILE_BYTES=1,
            UPLOAD_DIR=Path("."),
            _safe_ext=lambda *_args: "",
            _serialise_file=lambda value: value,
            _stub_ai_tags=lambda *_args: {},
        ),
        "admin_safe_wrapper": types.SimpleNamespace(
            safe_admin_endpoint=lambda endpoint: endpoint,
        ),
        "pymongo": types.SimpleNamespace(ReturnDocument=types.SimpleNamespace(AFTER=1)),
        "bson": types.SimpleNamespace(ObjectId=str),
        "motor": types.ModuleType("motor"),
        "motor.motor_asyncio": types.ModuleType("motor.motor_asyncio"),
    }


class Cursor:
    def __init__(self, rows, query=None):
        self.rows = list(rows)
        self.query = query or {}
        self.case_insensitive = False

    def collation(self, options):
        self.case_insensitive = options.get("strength") == 2
        return self

    def sort(self, fields):
        for field, direction in reversed(fields):
            self.rows.sort(
                key=lambda row: (row.get(field) is None, row.get(field) or ""),
                reverse=direction < 0,
            )
        return self

    async def to_list(self, length=None):
        rows = [
            row for row in self.rows
            if _matches(row, self.query, self.case_insensitive)
        ]
        return rows if length is None else rows[:length]


def _matches(row, query, case_insensitive=False):
    for key, expected in query.items():
        if key == "$or":
            if not any(_matches(row, item, case_insensitive) for item in expected):
                return False
        elif key == "$and":
            if not all(_matches(row, item, case_insensitive) for item in expected):
                return False
        else:
            actual = row.get(key)
            if isinstance(expected, dict) and "$in" in expected:
                if actual not in expected["$in"]:
                    return False
                continue
            if case_insensitive and isinstance(actual, str) and isinstance(expected, str):
                actual, expected = actual.casefold(), expected.casefold()
            if actual != expected:
                return False
    return True


class Collection:
    def __init__(self, rows):
        self.rows = list(rows)

    async def find_one(self, query, *_args, **_kwargs):
        return next((row for row in self.rows if _matches(row, query)), None)

    def find(self, query, *_args, **_kwargs):
        return Cursor(self.rows, query)


def _worker(worker_id, **values):
    return {
        "id": worker_id,
        "org_id": "org-a",
        "first_name": worker_id,
        "last_name": "Worker",
        "email": None,
        "deleted_at": None,
        **values,
    }


class MobileWorkerProfileTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.stubs = _dependency_stubs()
        cls.stubs["motor"].__path__ = []
        cls.stubs["motor.motor_asyncio"].AsyncIOMotorGridFSBucket = object
        cls.certifications = _load_module(
            "worker_certifications_mobile_profile_test",
            "worker_certifications.py",
            cls.stubs,
        )
        cls.workers = _load_module("workers_mobile_profile_test", "workers.py", cls.stubs)

    def setUp(self):
        self.cert_rows = [
            {
                "id": "cert-a",
                "org_id": "org-a",
                "worker_id": "worker-a",
                "name": "Electrical Licence",
                "category": "license",
                "expiry_date": "2099-12-31",
                "deleted_at": None,
            },
            {
                "id": "cert-deleted",
                "org_id": "org-a",
                "worker_id": "worker-a",
                "name": "Deleted ticket",
                "deleted_at": "deleted",
            },
            {
                "id": "cert-other-org",
                "org_id": "org-b",
                "worker_id": "worker-a",
                "name": "Other organisation ticket",
                "deleted_at": None,
            },
        ]
        self.db = types.SimpleNamespace(
            workers=Collection([_worker("worker-a", user_id="user-a", email="worker@example.com")]),
            worker_certifications=Collection(self.cert_rows),
            integration_configs=types.SimpleNamespace(find_one=None),
        )
        self.workers.db = self.db

    async def profile(self, user):
        with patch.dict(sys.modules, {"worker_certifications": self.certifications}):
            return await self.workers.get_my_worker_profile(user)

    async def test_user_id_link_returns_real_serialized_license_and_status(self):
        result = await self.profile({"id": "user-a", "org_id": "org-a", "email": "worker@example.com"})

        self.assertEqual(result["worker"]["id"], "worker-a")
        self.assertEqual([cert["id"] for cert in result["certifications"]], ["cert-a"])
        self.assertEqual(result["certifications"][0]["category"], "license")
        self.assertEqual(result["certifications"][0]["status"]["key"], "valid")

    async def test_explicit_worker_id_precedes_user_id_link(self):
        self.db.workers.rows.append(_worker("worker-explicit", user_id="user-a"))

        result = await self.profile({
            "id": "user-a", "org_id": "org-a", "worker_id": "worker-explicit",
        })

        self.assertEqual(result["worker"]["id"], "worker-explicit")

    async def test_preview_worker_id_is_authoritative_and_never_falls_back(self):
        self.db.workers.rows.append(_worker("worker-preview", email="preview@example.com"))

        preview = await self.profile({
            "id": "preview-user", "org_id": "org-a", "preview": True,
            "preview_worker_id": "worker-preview", "email": "worker@example.com",
        })
        missing_preview = await self.profile({
            "id": "user-a", "org_id": "org-a", "preview": True,
            "preview_worker_id": "missing-worker", "email": "worker@example.com",
        })

        self.assertEqual(preview["worker"]["id"], "worker-preview")
        self.assertIsNone(missing_preview["worker"])
        self.assertEqual(missing_preview["certifications"], [])

    async def test_simpro_id_is_used_before_email_fallback(self):
        self.db.workers.rows.extend([
            _worker("worker-simpro", simpro_employee_id=42),
            _worker("worker-email", email="worker@example.com"),
        ])

        result = await self.profile({
            "id": "legacy-user", "org_id": "org-a", "simpro_employee_id": 42,
            "email": "worker@example.com",
        })

        self.assertEqual(result["worker"]["id"], "worker-simpro")

    async def test_legacy_simpro_id_field_is_supported(self):
        self.db.workers.rows = [_worker("worker-legacy", simpro_id=42)]

        result = await self.profile({
            "id": "legacy-user", "org_id": "org-a", "simpro_employee_id": "42",
        })

        self.assertEqual(result["worker"]["id"], "worker-legacy")

    async def test_email_fallback_is_case_insensitive_when_unique(self):
        self.db.workers.rows = [_worker("worker-email", email="worker@example.com")]
        result = await self.profile({
            "id": "legacy-user", "org_id": "org-a", "email": "WORKER@EXAMPLE.COM",
        })

        self.assertEqual(result["worker"]["id"], "worker-email")

    async def test_explicit_worker_id_linked_to_another_user_fails_closed(self):
        self.db.workers.rows.append(_worker("worker-owned-by-other", user_id="other-user"))

        result = await self.profile({
            "id": "user-a", "org_id": "org-a", "worker_id": "worker-owned-by-other",
        })

        self.assertIsNone(result["worker"])

    async def test_ambiguous_or_other_user_linked_email_fails_closed(self):
        self.db.workers.rows.extend([
            _worker("worker-duplicate", email="worker@example.com"),
        ])
        ambiguous = await self.profile({
            "id": "legacy-user", "org_id": "org-a", "email": "worker@example.com",
        })

        self.db.workers.rows = [
            _worker("worker-owned-by-other", user_id="other-user", email="shared@example.com"),
        ]
        conflicting = await self.profile({
            "id": "legacy-user", "org_id": "org-a", "email": "SHARED@example.com",
        })

        self.assertIsNone(ambiguous["worker"])
        self.assertIsNone(conflicting["worker"])

    async def test_simpro_match_linked_to_another_user_is_not_exposed(self):
        self.db.workers.rows = [
            _worker("worker-owned-by-other", user_id="other-user", simpro_employee_id="42"),
        ]

        result = await self.profile({
            "id": "legacy-user", "org_id": "org-a", "simpro_employee_id": "42",
        })

        self.assertIsNone(result["worker"])
        self.assertEqual(result["certifications"], [])

    async def test_deleted_and_cross_organization_workers_are_not_resolved(self):
        self.db.workers.rows = [
            _worker("worker-deleted", user_id="user-a", deleted_at="deleted"),
            _worker("worker-other-org", user_id="user-a", org_id="org-b"),
        ]

        result = await self.profile({"id": "user-a", "org_id": "org-a"})

        self.assertIsNone(result["worker"])
        self.assertEqual(result["certifications"], [])


if __name__ == "__main__":
    unittest.main()