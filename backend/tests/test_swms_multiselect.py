"""Regression coverage for multiselect fields used by SWMS templates."""
from __future__ import annotations

import asyncio
import os
import sys
from types import SimpleNamespace

import pytest

_BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

import forms  # noqa: E402
from swms_template_seed import _SEEDED_FIELDS  # noqa: E402


def test_seeded_swms_multiselect_fields_have_options_and_are_required():
    by_id = {field["id"]: field for field in _SEEDED_FIELDS}

    assert by_id["high_risk_categories"]["type"] == "multiselect"
    assert by_id["high_risk_categories"]["required"] is True
    assert by_id["high_risk_categories"]["options"]
    assert by_id["ppe_required"]["type"] == "multiselect"
    assert by_id["ppe_required"]["required"] is True
    assert by_id["ppe_required"]["options"]


def test_template_cleaning_preserves_multiselect_type_and_options():
    field = {
        "id": "hazards",
        "label": "Hazards",
        "type": "multiselect",
        "required": True,
        "options": ["Open trench", "Live electrical"],
    }

    cleaned = forms._clean_field(field)

    assert cleaned["type"] == "multiselect"
    assert cleaned["options"] == field["options"]
    assert cleaned["required"] is True


def test_submission_snapshot_preserves_multiselect_type_and_array_value(monkeypatch):
    template = {
        "id": "swms-template",
        "name": "Safe Work Method Statement",
        "category": "swms",
        "fields": [{
            "id": "high_risk_categories",
            "label": "High-risk work categories",
            "type": "multiselect",
            "required": True,
            "options": ["Working at heights", "Confined space"],
        }],
    }

    class FakeTemplates:
        async def find_one(self, *_args, **_kwargs):
            return template

    class FakeSubmissions:
        inserted = None

        async def insert_one(self, doc):
            self.inserted = doc

    submissions = FakeSubmissions()
    monkeypatch.setattr(
        forms,
        "db",
        SimpleNamespace(form_templates=FakeTemplates(), form_submissions=submissions),
    )

    async def resolve_category(_template):
        return "swms"

    monkeypatch.setattr(forms, "resolve_template_category", resolve_category)
    body = forms.SubmissionIn(fields=[{
        "id": "high_risk_categories",
        "label": "Untrusted client label",
        "type": "text",
        "value": ["Working at heights", "Confined space"],
    }])
    user = {"id": "worker-1", "org_id": "org-1", "name": "Worker"}

    result = asyncio.run(forms.create_submission("swms-template", body, user))

    saved_field = result["fields"][0]
    assert saved_field["label"] == "High-risk work categories"
    assert saved_field["type"] == "multiselect"
    assert saved_field["value"] == ["Working at heights", "Confined space"]
    assert submissions.inserted["fields"] == result["fields"]


@pytest.mark.parametrize(
    ("value", "expected"),
    [([], "draft"), (["Working at heights"], "complete")],
)
def test_required_multiselect_submission_status(value, expected):
    template_fields = [{"id": "high_risk_categories", "type": "multiselect", "required": True}]
    submitted_fields = [{"id": "high_risk_categories", "value": value}]

    assert forms._submission_status(template_fields, submitted_fields) == expected