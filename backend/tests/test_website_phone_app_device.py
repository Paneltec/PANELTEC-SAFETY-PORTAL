"""Website phone app — reserved device id + portal-user pairing · pytests."""
from __future__ import annotations
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
BACKEND = REPO / "backend"
MOBILE = REPO / "mobile"


def _read(p): return p.read_text(encoding="utf-8")


PIN_MODULE = BACKEND / "auth_mobile_pin.py"
QR_MODULE = BACKEND / "mobile_auth.py"
MOBILE_AUTH = MOBILE / "src" / "services" / "auth.ts"


def _handler(src: str, name: str) -> str:
    start = src.index(f"async def {name}(")
    nxt = re.search(r"\n(@router\.|# ─)", src[start:])
    return src[start: start + nxt.start()] if nxt else src[start:]


def test_reserved_device_id_matches_mobile_client():
    backend_id = re.search(r'^WEB_DEVICE_ID = "([^"]+)"', _read(PIN_MODULE), re.M).group(1)
    mobile_id = re.search(r"export const WEB_DEVICE_ID = '([^']+)'", _read(MOBILE_AUTH)).group(1)
    assert backend_id == mobile_id == "paneltec-website"


def test_web_session_requires_portal_user_and_phone_permission():
    src = _read(PIN_MODULE)
    assert '@router.post("/web-session")' in src
    body = _handler(src, "web_session")
    assert "Depends(get_current_user)" in body
    assert '"mobile_preview", "view"' in body
    assert 'user.get("preview")' in body, "preview tokens must not mint a web session"


def test_web_session_never_writes_device_pairing():
    body = _handler(_read(PIN_MODULE), "web_session")
    for banned in ("update_one", "insert_one", "mobile_devices", "last_mobile_device_id",
                   "mobile_pin_hash"):
        assert banned not in body, f"web-session must not touch {banned}"
    assert '"device_id":                WEB_DEVICE_ID' in body


def test_reserved_id_rejected_by_pin_and_hint_flows():
    src = _read(PIN_MODULE)
    for name in ("pin_login", "device_hint"):
        assert "is_reserved_device_id(device_id)" in _handler(src, name), name


def test_reserved_id_rejected_by_qr_flows():
    src = _read(QR_MODULE)
    for name in ("redeem_onboarding_token", "pin_set", "pin_verify"):
        assert "is_reserved_device_id(device_id)" in _handler(src, name), name


def test_mobile_pairing_is_web_only():
    src = _read(MOBILE_AUTH)
    start = src.index("export async function pairWithPortalUser")
    assert "if (Platform.OS !== 'web') return false;" in src[start: start + 200]
