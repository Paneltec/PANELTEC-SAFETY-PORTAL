"""Phase 3.22 — Shared PDF template for every Paneltec Civil report.

Single source of truth for header strip, footer, section labels, field
grid, timeline, signatures, and the BaseDocTemplate factory. Every
report generator MUST migrate to this. Reports must look like siblings,
not strangers.

Layout philosophy:
  * 14mm slate header strip + orange status chip + orange brand mark
  * 8pt UPPERCASE orange section labels with a 1pt orange rule
  * Tight 18pt field rows, 9pt body, generous use of vertical space
  * Footer at 12mm — small muted timestamp + orange page number
  * Always render every standard section (Description, Attachments,
    Timeline, Signatures) even when empty — fills the page, gives the
    auditor a consistent shape, removes the 85%-whitespace problem.
"""
from __future__ import annotations
import io
from datetime import datetime
from typing import Iterable, Optional

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (BaseDocTemplate, Frame, Image, PageTemplate,
                                Paragraph, Spacer, Table, TableStyle, KeepTogether)
from reportlab.pdfgen.canvas import Canvas

from pdf_brand import (ORANGE, ORANGE_DEEP, ORANGE_PALE, SLATE, SLATE_INK,
                       SLATE_MUTED, SLATE_BORDER, SLATE_BAND, WHITE,
                       severity_palette)

# ──────────────────────────────────────────────────────────────────────
# Paragraph styles — shared across every report.
# ──────────────────────────────────────────────────────────────────────
_BASE = getSampleStyleSheet()

H1 = ParagraphStyle('PtcH1', parent=_BASE['Normal'], fontName='Helvetica-Bold',
                   fontSize=18, leading=22, textColor=SLATE, spaceAfter=2)
H2 = ParagraphStyle('PtcH2', parent=_BASE['Normal'], fontName='Helvetica',
                   fontSize=11, leading=14, textColor=SLATE_MUTED, spaceAfter=10)
SECTION = ParagraphStyle('PtcSection', parent=_BASE['Normal'], fontName='Helvetica-Bold',
                         fontSize=8, leading=10, textColor=ORANGE,
                         spaceBefore=10, spaceAfter=2, tracking=1.4)
BODY = ParagraphStyle('PtcBody', parent=_BASE['Normal'], fontName='Helvetica',
                     fontSize=9, leading=12.5, textColor=SLATE_INK, spaceAfter=3)
BODY_MUTED = ParagraphStyle('PtcBodyMuted', parent=BODY, textColor=SLATE_MUTED,
                            fontSize=8.5, leading=11)
META = ParagraphStyle('PtcMeta', parent=_BASE['Normal'], fontName='Helvetica',
                     fontSize=7.5, leading=10, textColor=SLATE_MUTED)
BULLET = ParagraphStyle('PtcBullet', parent=BODY, leftIndent=10, bulletIndent=0,
                       spaceAfter=2)
TIMELINE = ParagraphStyle('PtcTimeline', parent=BODY, fontSize=8.5, leading=11.5,
                          spaceAfter=2)

# ──────────────────────────────────────────────────────────────────────
# Page chrome — header strip + footer.
# ──────────────────────────────────────────────────────────────────────
HEADER_HEIGHT = 14 * mm
FOOTER_GAP    = 12 * mm
MARGIN_LR     = 18 * mm
MARGIN_TOP    = HEADER_HEIGHT + 4 * mm   # body starts 4mm under the header
MARGIN_BOT    = FOOTER_GAP + 6 * mm


def _draw_header(canv: Canvas, doc, title_eyebrow: str, status: Optional[str]):
    """Slate header strip with orange brand mark + optional status chip."""
    w, h = A4
    # Slate background strip
    canv.setFillColor(SLATE)
    canv.rect(0, h - HEADER_HEIGHT, w, HEADER_HEIGHT, fill=1, stroke=0)
    # Orange chevron mark (brand signature)
    canv.setFillColor(ORANGE)
    p = canv.beginPath()
    cx, cy = MARGIN_LR, h - HEADER_HEIGHT / 2
    p.moveTo(cx - 4, cy - 3)
    p.lineTo(cx, cy + 4)
    p.lineTo(cx + 4, cy - 3)
    p.close()
    canv.drawPath(p, stroke=0, fill=1)
    # Wordmark
    canv.setFillColor(WHITE)
    canv.setFont('Helvetica-Bold', 10.5)
    # v58.13.132fx — "PANELTEC CIVIL" → "THE PANELTEC GROUP" per the
    # Paneltec Group brand sweep.
    canv.drawString(cx + 8, h - HEADER_HEIGHT / 2 + 0.5, 'THE PANELTEC GROUP')
    canv.setFont('Helvetica', 7)
    canv.setFillColor(colors.HexColor('#94A3B8'))   # muted slate-400 on slate bg
    canv.drawString(cx + 8, h - HEADER_HEIGHT / 2 - 5, (title_eyebrow or 'WHS COMPLIANCE').upper())
    # Status chip — orange pill on the right
    if status:
        fg, bg = severity_palette(status)
        label = status.upper()[:18]
        tw = canv.stringWidth(label, 'Helvetica-Bold', 7) + 12
        chip_h = 9
        cx2 = w - MARGIN_LR - tw
        cy2 = h - HEADER_HEIGHT / 2 - chip_h / 2
        canv.setFillColor(bg)
        canv.roundRect(cx2, cy2, tw, chip_h, chip_h / 2, fill=1, stroke=0)
        canv.setFillColor(fg)
        canv.setFont('Helvetica-Bold', 7)
        canv.drawCentredString(cx2 + tw / 2, cy2 + 2, label)


def _draw_footer(canv: Canvas, doc, doc_id: Optional[str]):
    w, _ = A4
    ts = datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')
    canv.setFont('Helvetica', 7.5)
    canv.setFillColor(SLATE_MUTED)
    left = f'Generated {ts}'
    if doc_id:
        left += f'  ·  paneltec-civil-{doc_id[:8]}'
    canv.drawString(MARGIN_LR, FOOTER_GAP, left)
    # Orange page number — only colour on the footer line
    canv.setFillColor(ORANGE)
    canv.setFont('Helvetica-Bold', 7.5)
    canv.drawRightString(w - MARGIN_LR, FOOTER_GAP, f'Page {doc.page}')


def make_doc(buffer: io.BytesIO, eyebrow: str, status: Optional[str],
             doc_id: Optional[str] = None, org: Optional[dict] = None) -> BaseDocTemplate:
    """v160.3.9.11 — Returns a `BrandedDocTemplate` so every template
    that uses this factory (pre-starts, site diary, incidents,
    inspections, hazards, audit-exports) automatically renders the
    Phase 3.23 chrome (navy header band, gold accent stripe, org
    address block, warm-tan footer, page N of M) — no per-template
    rewrites required. The `eyebrow` + `status` + `doc_id` args are
    preserved (thread-through) so title_block/section_label helpers
    still emit their per-page copy.

    `org` is optional; when omitted the header falls back to the plain
    "PANELTEC / CIVIL" word-mark with no address."""
    from pdf_chrome import BrandedDocTemplate
    doc = BrandedDocTemplate(buffer, org=org or {},
                             report_title=eyebrow,
                             pagesize=A4, title=eyebrow)
    return doc


# ──────────────────────────────────────────────────────────────────────
# Flowable helpers.
# ──────────────────────────────────────────────────────────────────────
def title_block(title: str, subtitle: Optional[str] = None) -> list:
    """The H1 + muted subtitle + thin orange rule that introduces every report."""
    items: list = [Paragraph(title or 'Untitled report', H1)]
    if subtitle:
        items.append(Paragraph(subtitle, H2))
    # Orange rule
    rule = Table([['']], colWidths=[A4[0] - 2 * MARGIN_LR], rowHeights=[1])
    rule.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), ORANGE),
                              ('LINEBELOW', (0, 0), (-1, -1), 0, ORANGE)]))
    items.append(rule)
    items.append(Spacer(1, 4))
    return items


def section_label(text: str) -> list:
    """8pt UPPERCASE orange label + a 0.5pt orange rule underneath."""
    rule = Table([['']], colWidths=[A4[0] - 2 * MARGIN_LR], rowHeights=[0.6])
    rule.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), ORANGE)]))
    return [
        Spacer(1, 6),
        Paragraph(text.upper(), SECTION),
        rule,
        Spacer(1, 4),
    ]


def field_grid(fields: list[tuple[str, str | None]]) -> Table:
    """Two-column field grid. Left col 32mm slate label, right col body text."""
    rows = []
    for label, value in fields:
        val = value if (value is not None and str(value).strip() != '') else '—'
        rows.append([
            Paragraph(label.upper(), ParagraphStyle('lbl', fontName='Helvetica-Bold',
                                                   fontSize=7.5, leading=10,
                                                   textColor=SLATE_MUTED, tracking=0.8)),
            Paragraph(str(val).replace('<', '&lt;'), BODY),
        ])
    t = Table(rows, colWidths=[32 * mm, None])
    t.setStyle(TableStyle([
        ('VALIGN',         (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING',     (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING',  (0, 0), (-1, -1), 4),
        ('LEFTPADDING',    (0, 0), (-1, -1), 6),
        ('RIGHTPADDING',   (0, 0), (-1, -1), 6),
        ('ROWBACKGROUNDS', (0, 0), (-1, -1), [WHITE, SLATE_BAND]),
        ('LINEBELOW',      (0, 0), (-1, -1), 0.25, SLATE_BORDER),
    ]))
    return t


def bullets(items: Iterable[str] | None, fallback: str = '—') -> list:
    items = [s for s in (items or []) if s and str(s).strip()]
    if not items:
        return [Paragraph(fallback, BODY_MUTED)]
    return [Paragraph(f'•  {str(s).replace("<", "&lt;")}', BULLET) for s in items]


def description(text: str | None) -> list:
    text = (text or '').strip()
    if not text:
        return [Paragraph('No description provided.', BODY_MUTED)]
    safe = text.replace('<', '&lt;').replace('\n', '<br/>')
    return [Paragraph(safe, BODY)]


def timeline_section(events: Iterable[dict] | None) -> list:
    """Each event: {at: ISO, label: str, by: optional str}."""
    events = list(events or [])
    if not events:
        return [Paragraph('No timeline events recorded.', BODY_MUTED)]
    out = []
    for ev in events:
        at = ev.get('at') or ''
        try:
            at = datetime.fromisoformat(at.replace('Z', '+00:00')).strftime('%Y-%m-%d %H:%M')
        except Exception:
            pass
        label = (ev.get('label') or '').replace('<', '&lt;')
        by = ev.get('by')
        suffix = f"  ·  <font color='#64748B'>{by}</font>" if by else ''
        out.append(Paragraph(f"<font color='#F97316'><b>{at}</b></font>  {label}{suffix}", TIMELINE))
    return out


def signatures_section(roles: list[str] | None = None,
                       signatures: list[dict] | None = None) -> Table:
    """Signature block.

    v58.13.132ia-c — Optional ``signatures`` list carrying real signature
    payloads. Each entry is a dict with:
      · ``role``        — column label (defaults to positional role).
      · ``image``       — data-URI ("data:image/png;base64,…") OR raw
                          base64 string OR bytes. Rendered inline.
      · ``image_url``   — server-relative path ("/api/files/…").
                          Resolved via ``pdf_renderer._resolve_upload``.
      · ``signed_by``   — printed name shown BELOW the signature line.
      · ``signed_at``   — ISO timestamp shown BELOW the printed name.

    When ``signatures`` is missing or shorter than ``roles``, remaining
    columns render as blank signature boxes with only the role label —
    preserving the pre-.132ia-c behaviour for unpopulated slots.
    """
    roles = roles or ['Author', 'Approver']
    signatures = list(signatures or [])
    # Merge: pad `signatures` up to len(roles) so the two lists align.
    slots: list[dict] = []
    for i, r in enumerate(roles):
        sig = signatures[i] if i < len(signatures) else {}
        slots.append({
            'role': sig.get('role') or r,
            'image': sig.get('image'),
            'image_url': sig.get('image_url'),
            'signed_by': sig.get('signed_by'),
            'signed_at': sig.get('signed_at'),
        })

    def _resolve_flowable(slot: dict):
        raw = slot.get('image')
        url = slot.get('image_url')
        # Try raw / data-URI first.
        try:
            if raw:
                if isinstance(raw, bytes):
                    return Image(io.BytesIO(raw), width=48 * mm, height=20 * mm, kind='proportional')
                s = raw
                if isinstance(s, str):
                    if ',' in s and s.startswith('data:'):
                        s = s.split(',', 1)[1]
                    import base64
                    return Image(io.BytesIO(base64.b64decode(s, validate=False)),
                                 width=48 * mm, height=20 * mm, kind='proportional')
        except Exception:  # pragma: no cover — best-effort embed.
            pass
        try:
            if url:
                # Lazy import to avoid circular dep at module load.
                from pdf_renderer import _resolve_upload
                p = _resolve_upload(url)
                if p:
                    return Image(str(p), width=48 * mm, height=20 * mm, kind='proportional')
        except Exception:  # pragma: no cover
            pass
        return Paragraph('', BODY)

    # Top row: signature image (or blank).
    cells = [_resolve_flowable(s) for s in slots]
    # Second row: role label.
    labels = [Paragraph(s['role'], META) for s in slots]
    # Third row: signed_by + signed_at when present.
    ident = []
    for s in slots:
        parts = []
        if s.get('signed_by'):
            parts.append(str(s['signed_by']))
        if s.get('signed_at'):
            parts.append(str(s['signed_at'])[:19].replace('T', ' '))
        ident.append(Paragraph(' · '.join(parts), META) if parts else Paragraph('', META))

    col_w = (A4[0] - 2 * MARGIN_LR - (len(roles) - 1) * 8 * mm) / len(roles)
    t = Table([cells, labels, ident],
              colWidths=[col_w] * len(roles),
              rowHeights=[26 * mm, 10, 10])
    t.setStyle(TableStyle([
        ('LINEBELOW',    (0, 0), (-1, 0), 0.6, SLATE_BORDER),
        ('VALIGN',       (0, 0), (-1, -1), 'BOTTOM'),
        ('BOTTOMPADDING',(0, 0), (-1, 0), 2),
        ('TOPPADDING',   (0, 1), (-1, 2), 4),
        ('LEFTPADDING',  (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
    ]))
    return t


def photos_section(photo_refs: list) -> list:
    """v58.13.132ia-c — Embed evidence photos inline.

    ``photo_refs`` is a list of either:
      · plain strings (``/api/files/incidents/foo.jpg`` / data-URIs /
        filesystem paths), OR
      · dicts carrying ``url`` / ``file_url`` / ``data_url`` / ``stored_name``.

    Each resolvable ref renders as a proportional 90mm-wide inline
    Image with the filename beneath. Unresolved refs render an amber
    "unavailable" placeholder so the auditor still sees a slot.

    Returns an empty-list-fallback Paragraph when the list is empty so
    the caller can drop it straight into a story.
    """
    if not photo_refs:
        return [Paragraph('No evidence photos attached.', BODY_MUTED)]
    # Lazy import to avoid the pdf_template ⇄ pdf_renderer cycle.
    from pdf_renderer import _resolve_upload
    import base64

    out: list = []
    for i, ref in enumerate(photo_refs):
        url = ref if isinstance(ref, str) else (
            (ref or {}).get('file_url') or (ref or {}).get('url')
            or (ref or {}).get('data_url') or (ref or {}).get('stored_name'))
        if not url:
            out.append(Paragraph(f'Photo {i + 1}: [reference missing]', BODY_MUTED))
            continue
        caption = ((ref.get('filename') or ref.get('name') or ref.get('stored_name'))
                   if isinstance(ref, dict) else None)
        if not caption:
            caption = 'photo' if url.startswith('data:') else url.rsplit('/', 1)[-1]
        caption = caption[:64].replace('<', '&lt;')
        img_flowable = None
        # Data-URI branch — decode inline.
        if isinstance(url, str) and url.startswith('data:') and ',' in url:
            try:
                b = base64.b64decode(url.split(',', 1)[1], validate=False)
                img_flowable = Image(io.BytesIO(b), width=90 * mm, height=68 * mm,
                                     kind='proportional')
            except Exception:  # pragma: no cover
                img_flowable = None
        # Filesystem-relative branch — resolve under uploads/.
        if img_flowable is None:
            p = _resolve_upload(url) if isinstance(url, str) else None
            if p:
                try:
                    img_flowable = Image(str(p), width=90 * mm, height=68 * mm,
                                         kind='proportional')
                except Exception:  # pragma: no cover
                    img_flowable = None
        if img_flowable is not None:
            out.append(img_flowable)
            out.append(Paragraph(caption, META))
            out.append(Spacer(1, 4))
        else:
            out.append(Paragraph(f'Photo {i + 1}: [unavailable · {caption}]', BODY_MUTED))
    return out


def attachments_section(items: list[dict] | None) -> list:
    items = list(items or [])
    if not items:
        return [Paragraph('No attachments.', BODY_MUTED)]
    rows = []
    for it in items:
        name = (it.get('name') or it.get('file_url') or 'attachment').rsplit('/', 1)[-1]
        kind = it.get('kind') or 'file'
        rows.append([
            Paragraph(f"<b>•</b> {name.replace('<', '&lt;')}", BODY),
            Paragraph(kind, BODY_MUTED),
        ])
    t = Table(rows, colWidths=[None, 32 * mm])
    t.setStyle(TableStyle([
        ('VALIGN',         (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING',     (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING',  (0, 0), (-1, -1), 3),
        ('LEFTPADDING',    (0, 0), (-1, -1), 0),
        ('RIGHTPADDING',   (0, 0), (-1, -1), 0),
        ('LINEBELOW',      (0, 0), (-1, -2), 0.25, SLATE_BORDER),
    ]))
    return [t]


def data_table(headers: list[str], rows: list[list], col_widths: list | None = None) -> Table:
    """Compact data table for sub-records (checklist items, sign-ons,
    follow-up actions, etc). Slate header row + alternating row bands.
    Strings are escaped so user content can't bust ReportLab."""
    safe_rows = []
    for r in rows:
        safe_rows.append([
            Paragraph(str(c if c is not None else '—').replace('<', '&lt;'), BODY)
            for c in r
        ])
    head = [Paragraph(f"<b>{h.upper()}</b>",
                      ParagraphStyle('th', fontName='Helvetica-Bold', fontSize=7.5,
                                     leading=10, textColor=WHITE, tracking=0.8))
            for h in headers]
    t = Table([head] + safe_rows, colWidths=col_widths)
    t.setStyle(TableStyle([
        ('BACKGROUND',     (0, 0), (-1, 0), SLATE),
        ('TEXTCOLOR',      (0, 0), (-1, 0), WHITE),
        ('VALIGN',         (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING',     (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING',  (0, 0), (-1, -1), 4),
        ('LEFTPADDING',    (0, 0), (-1, -1), 6),
        ('RIGHTPADDING',   (0, 0), (-1, -1), 6),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [WHITE, SLATE_BAND]),
        ('LINEBELOW',      (0, 0), (-1, -1), 0.25, SLATE_BORDER),
    ]))
    return t


def evidence_sufficiency_line(data: dict) -> Paragraph:
    """Tiny one-liner directly under the title block summarising the
    audit-readiness of the record. Counts photos / controls /
    signatures / days-to-close from whatever shape the data presents.
    Keeps auditors from having to scroll just to triage."""
    parts: list[str] = []
    # Photos / attachments
    atts: list = list(data.get('attachments') or [])
    photos = list(data.get('evidence_photos') or data.get('photo_urls') or [])
    if data.get('photo_url'):
        photos.append(data['photo_url'])
    n_photos = len(atts) + len(photos)
    if n_photos:
        parts.append(f"{n_photos} photo{'s' if n_photos != 1 else ''}")
    # Controls / corrective actions / follow-ups
    ctrl = len(data.get('controls') or [])
    if ctrl: parts.append(f"{ctrl} control{'s' if ctrl != 1 else ''}")
    cor = len(data.get('corrective_actions') or [])
    if cor: parts.append(f"{cor} corrective action{'s' if cor != 1 else ''}")
    fu = len(data.get('follow_up_actions') or [])
    if fu: parts.append(f"{fu} follow-up{'s' if fu != 1 else ''}")
    # Signatures
    sigs = len(data.get('signatures') or [])
    if sigs: parts.append(f"{sigs} signature{'s' if sigs != 1 else ''}")
    # Days to close (only when status indicates closed)
    if str(data.get('status', '')).lower() in {'closed', 'resolved', 'complete', 'completed'}:
        try:
            created = datetime.fromisoformat((data.get('created_at') or '').replace('Z', '+00:00'))
            closed = datetime.fromisoformat((data.get('closed_at') or data.get('updated_at') or '').replace('Z', '+00:00'))
            days = max((closed - created).days, 0)
            parts.append(f"{days} day{'s' if days != 1 else ''} to close")
        except Exception:
            pass
    text = ('Evidence: ' + ' · '.join(parts)) if parts else 'Evidence: pending'
    return Paragraph(
        f"<i>{text}</i>",
        ParagraphStyle('PtcSufficiency', parent=BODY, fontName='Helvetica-Oblique',
                       fontSize=8, leading=10, textColor=SLATE_MUTED, spaceBefore=2, spaceAfter=6),
    )


__all__ = [
    'make_doc', 'title_block', 'section_label', 'field_grid', 'bullets',
    'description', 'timeline_section', 'signatures_section',
    'attachments_section', 'data_table', 'evidence_sufficiency_line',
    'KeepTogether', 'Spacer', 'Paragraph',
    'H1', 'H2', 'SECTION', 'BODY', 'BODY_MUTED', 'META',
]
