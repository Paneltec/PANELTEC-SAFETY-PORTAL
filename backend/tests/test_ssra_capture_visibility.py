"""Isolated regression coverage for mobile SSRA Capture visibility."""
from __future__ import annotations

import asyncio
import re
import sys
from copy import deepcopy
from pathlib import Path

from fastapi import Response

APP_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(APP_ROOT / "backend"))

import crud
import forms


def _field_value(document: dict, path: str):
    value = document
    for part in path.split("."):
        if not isinstance(value, dict) or part not in value:
            return None
        value = value[part]
    return value


def _matches(document: dict, query: dict) -> bool:
    for key, expected in query.items():
        if key == "$and":
            if not all(_matches(document, clause) for clause in expected):
                return False
        elif key == "$or":
            if not any(_matches(document, clause) for clause in expected):
                return False
        elif key == "$nor":
            if any(_matches(document, clause) for clause in expected):
                return False
        else:
            actual = _field_value(document, key)
            if isinstance(expected, dict):
                if "$in" in expected and actual not in expected["$in"]:
                    return False
                if "$regex" in expected:
                    options = re.IGNORECASE if "i" in expected.get("$options", "") else 0
                    if not isinstance(actual, str) or not re.search(expected["$regex"], actual, options):
                        return False
                if "$ne" in expected and actual == expected["$ne"]:
                    return False
                if "$not" in expected:
                    inner = expected["$not"]
                    options = re.IGNORECASE if "i" in inner.get("$options", "") else 0
                    if isinstance(actual, str) and re.search(inner["$regex"], actual, options):
                        return False
            elif expected is None:
                if actual is not None:
                    return False
            elif actual != expected:
                return False
    return True


class _Cursor:
    def __init__(self, rows: list[dict]):
        self.rows = rows

    def sort(self, key: str, direction: int):
        self.rows.sort(key=lambda row: row.get(key) or "", reverse=direction < 0)
        return self

    async def to_list(self, length=None):
        return deepcopy(self.rows if length is None else self.rows[:length])


class _Collection:
    def __init__(self, rows=None):
        self.rows = deepcopy(rows or [])

    def find(self, query=None, projection=None):
        return _Cursor([row for row in self.rows if _matches(row, query or {})])

    async def find_one(self, query=None, projection=None):
        return next((deepcopy(row) for row in self.rows if _matches(row, query or {})), None)

    async def insert_one(self, row):
        self.rows.append(deepcopy(row))

    async def count_documents(self, query):
        return sum(_matches(row, query) for row in self.rows)

    async def update_one(self, query, update):
        for row in self.rows:
            if _matches(row, query):
                row.update(deepcopy(update.get("$set", {})))
                return type("UpdateResult", (), {"matched_count": 1})()
        return type("UpdateResult", (), {"matched_count": 0})()


class _Database:
    def __init__(self):
        self.collections = {
            "form_templates": _Collection(),
            "form_submissions": _Collection(),
            "risk_assessments": _Collection(),
            "archive_audit": _Collection(),
        }

    def __getattr__(self, name):
        return self.collections[name]

    def __getitem__(self, name):
        return self.collections[name]


def _endpoint(router, suffix: str):
    return next(route.endpoint for route in router.routes if route.path.endswith(suffix))


def test_mobile_ssra_submission_is_visible_in_ssra_capture(monkeypatch):
    database = _Database()
    monkeypatch.setattr(forms, "db", database)
    monkeypatch.setattr(crud, "db", database)
    monkeypatch.setattr(
        forms, "resolve_template_category",
        lambda template: asyncio.sleep(0, result=template.get("category", "general")),
    )
    user = {"id": "worker-1", "org_id": "org-1", "role": "admin", "name": "Worker"}
    database.form_templates.rows.append({
        "id": "tpl-ssra", "org_id": "org-1", "deleted_at": None,
        "name": "Construction & Excavation SSRA", "category": "ssra",
        "fields": [{"id": "hazards", "label": "Hazards", "type": "text"}],
    })

    async def exercise():
        submitted = await forms.create_submission(
            "tpl-ssra",
            forms.SubmissionIn(fields=[{"id": "hazards", "value": "Uneven ground"}]),
            user,
        )
        submitted_row = next(row for row in database.form_submissions.rows
                             if row["id"] == submitted["id"])
        submitted_row["submitted_at"] = "2026-06-05T00:00:00+00:00"

        database.form_submissions.rows.extend([
            {
                "id": "legacy-ra-category", "org_id": "org-1", "deleted_at": None,
                "archived_at": None, "template_id": "old-1",
                "template_name_snapshot": "Drain Cleaning SSRA",
                "template_category_snapshot": "risk_assessment",
                "submitted_by": "worker-1", "submitted_at": "2026-06-04T00:00:00+00:00",
                "fields": [],
            },
            {
                "id": "legacy-other-category", "org_id": "org-1", "deleted_at": None,
                "archived_at": None, "template_id": "old-2",
                "template_name_snapshot": "Site-Specific_Risk Assessment — Viatec",
                "template_category_snapshot": "pre_start",
                "submitted_by": "worker-1", "submitted_at": "2026-06-03T00:00:00+00:00",
                "fields": [],
            },
            {
                "id": "ssra-category-no-keyword", "org_id": "org-1", "deleted_at": None,
                "archived_at": None, "template_id": "old-3",
                "template_name_snapshot": "Field Assessment", "template_category_snapshot": "ssra",
                "submitted_by": "worker-2", "submitted_at": "2026-06-02T00:00:00+00:00",
                "fields": [],
            },
            {
                "id": "archived-ssra", "org_id": "org-1", "deleted_at": None,
                "archived_at": "2026-06-01T00:00:00+00:00", "template_id": "old-4",
                "template_name_snapshot": "Archived SSRA", "template_category_snapshot": "ssra",
                "submitted_by": "worker-1", "submitted_at": "2026-06-01T00:00:00+00:00",
                "fields": [],
            },
            {
                "id": "other-org-ssra", "org_id": "org-2", "deleted_at": None,
                "archived_at": None, "template_id": "old-5",
                "template_name_snapshot": "Other Org SSRA", "template_category_snapshot": "ssra",
                "submitted_by": "worker-1", "submitted_at": "2026-06-07T00:00:00+00:00",
                "fields": [],
            },
            {
                "id": "unrelated-risk", "org_id": "org-1", "deleted_at": None,
                "archived_at": None, "template_id": "old-6",
                "template_name_snapshot": "Excavation Risk Assessment",
                "template_category_snapshot": "risk_assessment", "submitted_by": "worker-1",
                "submitted_at": "2026-06-08T00:00:00+00:00", "fields": [],
            },
        ])
        database.risk_assessments.rows.extend([
            {"id": "native-ssra", "org_id": "org-1", "deleted_at": None,
             "archived_at": None, "title": "Viatec Site Specific Risk Assessment",
             "created_by": "worker-1", "created_at": "2026-06-06T00:00:00+00:00"},
            {"id": "native-unrelated", "org_id": "org-1", "deleted_at": None,
             "archived_at": None, "title": "Generic Risk Assessment",
             "created_by": "worker-1", "created_at": "2026-06-09T00:00:00+00:00"},
        ])

        list_ssra = _endpoint(crud.risk_assessments_router, "/ssra")
        first_response = Response()
        first = await list_ssra(
            response=first_response, workspace_id=None, include_archived=False,
            scope=None, limit=2, offset=0, user=user,
        )
        second = await list_ssra(
            response=Response(), workspace_id=None, include_archived=False,
            scope=None, limit=2, offset=2, user=user,
        )
        third = await list_ssra(
            response=Response(), workspace_id=None, include_archived=False,
            scope=None, limit=2, offset=4, user=user,
        )
        assert first_response.headers["X-Total-Count"] == "5"
        assert first_response.headers["X-Archived-Count"] == "1"
        assert len(first) == 2 and len(second) == 2 and len(third) == 1
        active_ids = {row["id"] for row in first + second + third}
        assert active_ids == {
            submitted["id"], "legacy-ra-category", "legacy-other-category",
            "native-ssra", "ssra-category-no-keyword",
        }
        assert "unrelated-risk" not in active_ids
        assert "other-org-ssra" not in active_ids
        assert "archived-ssra" not in active_ids

        archived_page = await list_ssra(
            response=Response(), workspace_id=None, include_archived=True,
            scope=None, limit=20, offset=0, user=user,
        )
        assert "archived-ssra" in {row["id"] for row in archived_page}

        archive = _endpoint(crud.risk_assessments_router, "/{item_id}/archive")
        unarchive = _endpoint(crud.risk_assessments_router, "/{item_id}/unarchive")
        await archive("ssra-category-no-keyword", None, user)
        archived_row = await database.form_submissions.find_one(
            {"id": "ssra-category-no-keyword"})
        assert archived_row["archived_at"]
        await unarchive("ssra-category-no-keyword", user)
        restored_row = await database.form_submissions.find_one(
            {"id": "ssra-category-no-keyword"})
        assert restored_row["archived_at"] is None

        async def own_records_only(_user, _resource, _scope):
            return "worker-1"

        monkeypatch.setattr(crud, "resolve_team_scope", own_records_only)
        team_page = await list_ssra(
            response=Response(), workspace_id=None, include_archived=False,
            scope=None, limit=20, offset=0, user=user,
        )
        team_ids = {row["id"] for row in team_page}
        assert "ssra-category-no-keyword" not in team_ids
        assert "legacy-ra-category" in team_ids

    asyncio.run(exercise())