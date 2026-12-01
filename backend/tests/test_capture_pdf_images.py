"""Regression coverage for authenticated photo rendering in submissions and PDFs."""
from __future__ import annotations

import asyncio
import base64
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"


def _tiny_png_data_uri() -> str:
    raw = (
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR4"
        "2mNgAAIAAAUAAeImBZsAAAAASUVORK5CYII="
    )
    return f"data:image/png;base64,{raw}"


def _image_count(pdf_bytes: bytes) -> int:
    assert pdf_bytes.startswith(b"%PDF")
    return pdf_bytes.count(b"/Subtype /Image")


def test_hydrate_pdf_images_reads_nested_gridfs_photo_urls(monkeypatch):
    import uploads_storage
    from pdf_image_hydration import hydrate_pdf_images

    calls = []
    png = base64.b64decode(_tiny_png_data_uri().split(",", 1)[1])

    async def fake_read_upload(subdir, parts):
        calls.append((subdir, list(parts)))
        if parts[-1] == "missing.jpg":
            return None
        return png, "image/png"

    monkeypatch.setattr(uploads_storage, "read_upload", fake_read_upload)
    payload = {
        "photo_url": "/api/files/hazards/hazard-1.jpg",
        "checklist_items": [{"photo_url": "/api/files/inspections/item-1.png"}],
        "photo_urls": ["/api/files/pre_starts/no-extension"],
        "signatures": [{"image_url": "/api/files/incidents/signature-no-extension"}],
        "fields": [{"type": "photo", "value": [
            {"file_url": "/api/files/form_photos/sub-1/photo.png"},
        ]}],
        "attachments": [{"file_url": "/api/files/form_attachments/report.pdf"}],
        "evidence_photos": ["/api/files/incidents/missing.jpg"],
    }

    hydrated = asyncio.run(hydrate_pdf_images(payload))

    assert hydrated["photo_url"].startswith("data:image/png;base64,")
    assert hydrated["checklist_items"][0]["photo_url"].startswith("data:image/png;base64,")
    assert hydrated["photo_urls"][0].startswith("data:image/png;base64,")
    assert hydrated["signatures"][0]["image_url"].startswith("data:image/png;base64,")
    assert hydrated["fields"][0]["value"][0]["file_url"].startswith("data:image/png;base64,")
    assert hydrated["attachments"][0]["file_url"].endswith("report.pdf")
    assert hydrated["evidence_photos"][0].endswith("missing.jpg")
    assert calls == [
        ("hazards", ["hazard-1.jpg"]),
        ("inspections", ["item-1.png"]),
        ("pre_starts", ["no-extension"]),
        ("form_photos", ["sub-1", "photo.png"]),
        ("incidents", ["signature-no-extension"]),
        ("incidents", ["missing.jpg"]),
    ]


def test_form_pdf_embeds_data_uri_in_persisted_file_url():
    from forms_pdf import render_form_submission_pdf

    submission = {
        "id": "sub-photo-1",
        "template_name_snapshot": "Photo report",
        "fields": [{
            "field_id": "site_photo",
            "label": "Site photo",
            "type": "photo",
            "value": [{"filename": "site.png", "file_url": _tiny_png_data_uri()}],
        }, {
            "field_id": "compliance",
            "label": "Compliance",
            "type": "compliance",
            "value": {"status": "compliant", "photos": [
                {"filename": "compliance.png", "file_url": _tiny_png_data_uri()},
            ]},
        }],
    }

    assert _image_count(render_form_submission_pdf(submission, {})) >= 2


def test_legacy_form_photo_stored_name_is_hydrated_from_gridfs_and_embedded(monkeypatch):
    import uploads_storage
    from forms_pdf import render_form_submission_pdf
    from pdf_image_hydration import hydrate_pdf_images

    png = base64.b64decode(_tiny_png_data_uri().split(",", 1)[1])
    calls = []

    async def fake_read_upload(subdir, parts):
        calls.append((subdir, list(parts)))
        return png, "image/png"

    monkeypatch.setattr(uploads_storage, "read_upload", fake_read_upload)
    submission = {
        "id": "sub-photo-1",
        "template_name_snapshot": "Vehicle / Defects",
        "fields": [{
            "field_id": "vehicle_photo",
            "label": "Photo of Vehicle / Defects",
            "type": "photo",
            "value": [{"filename": "photo_0.jpg", "stored_name": "photo_0.jpg"}],
        }],
    }

    hydrated = asyncio.run(hydrate_pdf_images(submission))

    assert hydrated["fields"][0]["value"][0]["data_url"].startswith("data:image/png;base64,")
    assert calls == [("form_photos", ["sub-photo-1", "photo_0.jpg"])]
    assert _image_count(render_form_submission_pdf(hydrated, {})) >= 1


def test_prestart_diary_inspection_and_hazard_pdfs_embed_photos():
    from pdf_renderer import (
        render_hazard_pdf,
        render_inspection_pdf,
        render_pre_start_pdf,
        render_site_diary_pdf,
    )

    photo = _tiny_png_data_uri()
    records = [
        render_pre_start_pdf({"id": "pre-1", "date": "2026-01-01", "photo_url": photo}),
        render_site_diary_pdf({
            "id": "diary-1", "date": "2026-01-01",
            "structured_log": {"activities": [{"photo_url": photo}]},
        }),
        render_inspection_pdf({
            "id": "inspection-1", "date": "2026-01-01",
            "checklist_items": [{"label": "Guard rail", "response": "pass", "photo_url": photo}],
        }),
        render_hazard_pdf({"id": "hazard-1", "title": "Open edge", "photo_url": photo}),
    ]

    assert all(_image_count(pdf) >= 1 for pdf in records)


def test_prestart_and_hazard_templates_always_include_photo_sections():
    renderer = (BACKEND / "pdf_renderer.py").read_text(encoding="utf-8")

    assert renderer.count("story += P.section_label('Evidence photos')") >= 2
    assert "story += P.photos_section(photo_refs)" in renderer


def test_capture_and_form_pdf_routes_hydrate_images_before_rendering():
    pdf_routes = (BACKEND / "pdf_routes.py").read_text(encoding="utf-8")
    forms = (BACKEND / "forms.py").read_text(encoding="utf-8")

    assert "await hydrate_pdf_images(doc)" in pdf_routes
    assert "await hydrate_pdf_images(sub)" in forms


def test_mobile_form_runner_uploads_captured_photos_after_submission_creation():
    runner = (ROOT / "mobile" / "app" / "forms" / "[id]" / "index.tsx").read_text(encoding="utf-8")

    create_submission = runner.index("const submission = await submitForm(template.id, payload);")
    upload_photos = runner.index("await uploadFormPhotos(submission.id, field.id, photoUris);")
    clear_draft = runner.index("await clearDraft();", upload_photos)
    navigate_to_submitted = runner.index("router.replace({", clear_draft)

    assert "uploadFormPhotos," in runner
    assert "typeof value === 'string' && value.trim()" in runner
    assert "typeof uri === 'string' && uri.trim()" in runner
    assert "photos: []" in runner
    assert create_submission < upload_photos < clear_draft < navigate_to_submitted


def test_mobile_form_photo_upload_uses_native_multipart_files_and_runtime_boundary():
    forms_service = (ROOT / "mobile" / "src" / "services" / "forms.ts").read_text(encoding="utf-8")
    upload_helper = forms_service[forms_service.index("export async function uploadFormPhotos"):]

    assert "Platform.OS === 'web'" in upload_helper
    assert "uri: photoUri" in upload_helper
    assert "name: filename" in upload_helper
    assert "type: uploadMimeType" in upload_helper
    assert "const uploadMimeType = mimeType || 'image/jpeg'" in upload_helper
    assert "'Content-Type': 'multipart/form-data'" not in upload_helper


def test_admin_form_submission_viewer_renders_legacy_photo_url_shapes():
    viewer = (FRONTEND / "src" / "pages" / "Forms.jsx").read_text(encoding="utf-8")
    submission_view = viewer[viewer.index("export function SubmissionViewModal"):]

    assert "typeof photo === 'string'" in submission_view
    assert "photo?.file_url" in submission_view
    assert "photo?.url" in submission_view
    assert "photo?.src" in submission_view
    assert "openAuthedFile(photo.url" in submission_view
    assert "<AuthedImage rawSrc={photo.url}" in submission_view


def test_submission_viewer_uses_authenticated_photo_and_lightbox_urls():
    viewer = (FRONTEND / "src" / "components" / "SubmissionViewer.jsx").read_text(encoding="utf-8")
    authed_image = (FRONTEND / "src" / "components" / "AuthedImage.jsx").read_text(encoding="utf-8")

    assert "<AuthedImage rawSrc={url}" in viewer
    assert "filesUrl(url)" in viewer
    assert "<img src={url}" not in viewer
    assert "rawSrc.startsWith('data:')" in authed_image
    assert "url?.startsWith('blob:')" in viewer