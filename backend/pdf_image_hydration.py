"""Hydrate GridFS-backed image URLs before synchronous PDF rendering."""
from __future__ import annotations

import base64
import mimetypes
import re
from urllib.parse import unquote, urlsplit


_IMAGE_MIMES = {
    "image/bmp",
    "image/gif",
    "image/jpeg",
    "image/png",
    "image/tiff",
    "image/webp",
}


def _image_upload_ref(url: str, assume_image: bool = False) -> tuple[str, list[str], str | None] | None:
    path = unquote(urlsplit(url).path).lstrip("/")
    segments = path.split("/")
    if segments[:2] == ["api", "files"]:
        segments = segments[2:]
    elif segments[:1] == ["files"]:
        segments = segments[1:]
    else:
        return None

    if len(segments) < 2 or any(part in {"", ".", ".."} for part in segments):
        return None
    mime = mimetypes.guess_type(segments[-1])[0]
    if mime not in _IMAGE_MIMES and (not assume_image or mime is not None):
        return None
    return segments[0], segments[1:], mime


async def hydrate_pdf_images(payload):
    """Return a copy of ``payload`` with readable GridFS image URLs inlined.

    Only image-file URLs under the uploads API are fetched. Missing GridFS
    blobs and legacy disk-backed values remain unchanged for renderer fallback.
    """
    from uploads_storage import read_upload

    cache: dict[str, str] = {}
    form_submission_id = (
        payload.get("id")
        if isinstance(payload, dict) and isinstance(payload.get("fields"), list)
        else None
    )
    photo_keys = {
        "photo", "photos", "photo_url", "photo_urls", "evidence_photos",
        "image", "image_url",
    }

    def _attachment_is_image(value) -> bool:
        if not isinstance(value, dict):
            return _image_upload_ref(value) is not None
        mime = str(value.get("mime") or value.get("content_type") or "").split(";", 1)[0].lower()
        kind = str(value.get("kind") or value.get("type") or "").lower()
        if mime.startswith("image/") or "photo" in kind or "image" in kind:
            return True
        return any(
            _image_upload_ref(value.get(key)) is not None
            for key in ("file_url", "url", "data_url", "photo_url")
            if isinstance(value.get(key), str)
        )

    async def _hydrate(value, assume_image: bool = False):
        if isinstance(value, dict):
            photo_field = assume_image or str(value.get("type") or "").lower() == "photo"
            hydrated = {}
            for key, item in value.items():
                normalized = str(key).lower()
                child_is_image = photo_field or normalized in photo_keys
                if normalized == "attachments":
                    if isinstance(item, list):
                        hydrated[key] = [
                            await _hydrate(attachment, _attachment_is_image(attachment))
                            for attachment in item
                        ]
                    else:
                        hydrated[key] = await _hydrate(item, _attachment_is_image(item))
                else:
                    hydrated[key] = await _hydrate(item, child_is_image)

            stored_name = value.get("stored_name")
            if (
                photo_field
                and isinstance(form_submission_id, str)
                and re.fullmatch(r"[A-Za-z0-9._-]+", form_submission_id)
                and form_submission_id not in {".", ".."}
                and ".." not in form_submission_id
                and isinstance(stored_name, str)
                and re.fullmatch(r"[A-Za-z0-9._-]+", stored_name)
                and ".." not in stored_name
                and mimetypes.guess_type(stored_name)[0] in _IMAGE_MIMES
                and not any(
                    isinstance(hydrated.get(key), str)
                    and hydrated[key].startswith("data:image/")
                    for key in ("data_url", "file_url", "url")
                )
            ):
                derived_url = f"/api/files/form_photos/{form_submission_id}/{stored_name}"
                derived_data = await _hydrate(derived_url, assume_image=True)
                if isinstance(derived_data, str) and derived_data.startswith("data:image/"):
                    hydrated["data_url"] = derived_data
            return hydrated
        if isinstance(value, list):
            return [await _hydrate(item, assume_image) for item in value]
        if not isinstance(value, str):
            return value

        ref = _image_upload_ref(value, assume_image=assume_image)
        if ref is None:
            return value
        if value in cache:
            return cache[value]

        subdir, parts, fallback_mime = ref
        try:
            hit = await read_upload(subdir, parts)
        except Exception:
            return value
        if hit is None:
            return value

        data, stored_mime = hit
        stored_type = (stored_mime or "").split(";", 1)[0].lower()
        if stored_type in _IMAGE_MIMES:
            mime = stored_type
        elif stored_type and stored_type not in {"application/octet-stream", "binary/octet-stream"}:
            return value
        else:
            mime = fallback_mime
        if mime not in _IMAGE_MIMES or not data:
            return value

        result = f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"
        cache[value] = result
        return result

    return await _hydrate(payload)