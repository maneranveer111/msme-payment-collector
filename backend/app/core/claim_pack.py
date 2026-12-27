import csv
import hashlib
import io
import uuid
import zipfile
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.core.config import get_settings
from app.core.storage import get_storage_backend
from app.domain.templates import format_inr
from app.models.acceptance import AcceptanceEvent
from app.models.claim import Claim, ClaimEvent, DebtAcknowledgement
from app.models.dispute import Dispute
from app.models.document import Document
from app.models.payment import Adjustment, AdjustmentVoid, Payment, PaymentAllocation, PaymentEvent
from app.models.reminder import Promise, Reminder


class ClaimPackError(Exception):
    """Raised when claim pack generation fails safely."""


def _csv_safe(val: Any) -> str:
    s = "" if val is None else str(val)
    if s and s[0] in ("=", "+", "-", "@"):
        return "'" + s
    return s


def _make_csv_bytes(headers: list[str], rows: list[list[Any]]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(headers)
    for row in rows:
        writer.writerow([_csv_safe(c) for c in row])
    return buf.getvalue().encode("utf-8")


def _fmt_d(val: str | date | None) -> str:
    if not val:
        return "-"
    if isinstance(val, date):
        return val.strftime("%d/%m/%Y")
    return date.fromisoformat(str(val)[:10]).strftime("%d/%m/%Y")


def _compute_manifest_sha256(hashes: list[str]) -> str:
    payload = "\n".join(sorted(hashes)).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _build_pdf_bytes(
    snapshot: dict[str, Any],
    unverified_rates: list[dict[str, Any]],
) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=18 * mm,
        title="Statement of Account - MSME Claim Pack",
    )
    styles = getSampleStyleSheet()
    story: list[Any] = []

    biz = snapshot["business"]
    buyer = snapshot["buyer"]
    as_of_str = snapshot["as_of"]
    invoices_snap = snapshot["invoices"]

    story.append(Paragraph("Statement of Account (MSMED Act, 2006 Claim Pack)", styles["Title"]))
    story.append(Spacer(1, 4 * mm))
    story.append(
        Paragraph(
            f"<b>Supplier:</b> {biz['name']} | <b>Udyam:</b> {biz.get('udyam_number') or 'Not set'}<br/>"
            f"<b>Buyer:</b> {buyer['name']} | <b>GSTIN:</b> {buyer.get('gstin') or 'Not set'}<br/>"
            f"<b>As of Date:</b> {_fmt_d(as_of_str)}",
            styles["Normal"],
        )
    )
    story.append(Spacer(1, 4 * mm))

    if unverified_rates:
        story.append(
            Paragraph(
                "<b>WARNING:</b> One or more RBI Bank Rate entries used in this working are marked unverified. "
                "Verify rates against official RBI notifications before filing.",
                styles["Normal"],
            )
        )
        story.append(Spacer(1, 3 * mm))

    # Invoice summary table
    inv_table_data: list[list[str]] = [
        [
            "Invoice No",
            "Inv Date",
            "Accepted",
            "Due Date",
            "Total (Rs)",
            "Paid (Rs)",
            "Adj (Rs)",
            "Int Chg (Rs)",
            "Int Paid (Rs)",
            "Bal Due (Rs)",
        ]
    ]
    grand_total = Decimal("0.00")
    grand_paid = Decimal("0.00")
    grand_adj = Decimal("0.00")
    grand_int_chg = Decimal("0.00")
    grand_int_paid = Decimal("0.00")
    grand_bal = Decimal("0.00")

    for inv in invoices_snap:
        tot = Decimal(inv["total_amount"])
        paid = Decimal(inv["total_paid"])
        adj = Decimal(inv["total_adjustments"])
        ichg = Decimal(inv["total_interest_charged"])
        ipaid = Decimal(inv["total_interest_paid"])
        bal = Decimal(inv["balance_due"])
        grand_total += tot
        grand_paid += paid
        grand_adj += adj
        grand_int_chg += ichg
        grand_int_paid += ipaid
        grand_bal += bal
        inv_table_data.append(
            [
                inv["invoice_number"],
                _fmt_d(inv["invoice_date"]),
                _fmt_d(inv.get("acceptance_date")),
                _fmt_d(inv.get("appointed_day")),
                format_inr(tot),
                format_inr(paid),
                format_inr(adj),
                format_inr(ichg),
                format_inr(ipaid),
                format_inr(bal),
            ]
        )

    inv_table_data.append(
        [
            "GRAND TOTAL",
            "",
            "",
            "",
            format_inr(grand_total),
            format_inr(grand_paid),
            format_inr(grand_adj),
            format_inr(grand_int_chg),
            format_inr(grand_int_paid),
            format_inr(grand_bal),
        ]
    )

    t = Table(inv_table_data, repeatRows=1)
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                ("FONTSIZE", (0, 0), (-1, -1), 7),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#f1f5f9")),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
            ]
        )
    )
    story.append(t)
    story.append(Spacer(1, 5 * mm))

    # Interest working per invoice (from ledger stretches + payments/adjustments)
    for inv in invoices_snap:
        story.append(
            Paragraph(
                f"<b>Interest Working - Invoice {inv['invoice_number']}</b>",
                styles["Heading3"],
            )
        )
        if inv.get("acceptance_basis"):
            story.append(
                Paragraph(
                    f"<b>Acceptance Basis:</b> {inv['acceptance_basis']}",
                    styles["Normal"],
                )
            )
        working = inv.get("interest_working", [])
        if not working:
            rows = inv.get("interest_rows", [])
            if not rows:
                story.append(Paragraph("No interest rows accrued.", styles["Normal"]))
            else:
                wdata: list[list[str]] = [
                    [
                        "Period Start",
                        "Period End",
                        "Bank %",
                        "Annual %",
                        "Base (Rs)",
                        "Interest (Rs)",
                        "Period",
                    ]
                ]
                for r in rows:
                    wdata.append(
                        [
                            _fmt_d(r["period_start"]),
                            _fmt_d(r["period_end"]),
                            str(r["bank_rate"]),
                            str(r["annual_rate"]),
                            format_inr(Decimal(r["opening_balance"])),
                            format_inr(Decimal(r["interest"])),
                            "Partial" if r.get("is_partial") else "Full",
                        ]
                    )
                wt = Table(wdata, repeatRows=1)
                wt.setStyle(
                    TableStyle(
                        [
                            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#334155")),
                            ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                            ("FONTSIZE", (0, 0), (-1, -1), 7),
                            ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                        ]
                    )
                )
                story.append(wt)
        else:
            wdata = [
                [
                    "Start / Date",
                    "End",
                    "Type",
                    "Rate %",
                    "Base (Rs)",
                    "Amount (Rs)",
                    "Applied (Int / Prin)",
                    "Bal After (Rs)",
                ]
            ]
            for r in working:
                if r["kind"] == "INTEREST":
                    rate_lbl = f"{r['bank_rate']} / {r['annual_rate']}%"
                    period_lbl = "Partial" if r.get("is_partial") else "Full"
                    wdata.append(
                        [
                            _fmt_d(r.get("period_start") or r["line_date"]),
                            _fmt_d(r.get("period_end") or r["line_date"]),
                            f"Interest ({period_lbl})",
                            rate_lbl,
                            format_inr(Decimal(r["interest_bearing_base"] or "0")),
                            format_inr(Decimal(r["amount"])),
                            "-",
                            format_inr(Decimal(r["balance_after"])),
                        ]
                    )
                else:
                    ai = format_inr(Decimal(r["applied_to_interest"] or "0"))
                    ap = format_inr(Decimal(r["applied_to_principal"] or "0"))
                    wdata.append(
                        [
                            _fmt_d(r["line_date"]),
                            "-",
                            r["kind"].replace("_", " ").title(),
                            "-",
                            "-",
                            format_inr(Decimal(r["amount"])),
                            f"Int {ai} / Prin {ap}",
                            format_inr(Decimal(r["balance_after"])),
                        ]
                    )
            wt = Table(wdata, repeatRows=1)
            wt.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#334155")),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                        ("FONTSIZE", (0, 0), (-1, -1), 6.5),
                        ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                    ]
                )
            )
            story.append(wt)
        story.append(Spacer(1, 4 * mm))

    # Rates used
    story.append(Paragraph("<b>RBI Bank Rates Used</b>", styles["Heading3"]))
    rates_used = snapshot.get("rates_used", [])
    if rates_used:
        rdata = [["Effective From", "Bank Rate %", "Annual Rate (3x) %", "Verified", "Source"]]
        for rt in rates_used:
            rdata.append(
                [
                    _fmt_d(rt["effective_from"]),
                    str(rt["bank_rate"]),
                    str(Decimal(rt["bank_rate"]) * 3),
                    "Yes" if rt["verified"] else "No (VERIFY)",
                    rt.get("source", ""),
                ]
            )
        rt_table = Table(rdata, repeatRows=1)
        rt_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#334155")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                    ("FONTSIZE", (0, 0), (-1, -1), 7),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                ]
            )
        )
        story.append(rt_table)
    story.append(Spacer(1, 4 * mm))

    # Payments & Adjustments list
    story.append(Paragraph("<b>Payments &amp; Adjustments</b>", styles["Heading3"]))
    pa_data = [
        [
            "Invoice",
            "Type",
            "Chq No / Bank",
            "Received",
            "Effective",
            "State",
            "Verified",
            "Stmt Date",
            "Amount (Rs)",
            "Ref / Reason",
        ]
    ]
    for inv in invoices_snap:
        for p in inv.get("payments", []):
            chq_bank = " / ".join(
                x for x in (p.get("cheque_number"), p.get("bank_name")) if x
            ) or "-"
            ver_str = (
                f"Yes ({_fmt_d(p.get('verified_date'))})"
                if p.get("verified")
                else "No"
            )
            pa_data.append(
                [
                    inv["invoice_number"],
                    f"Payment ({p['mode']})",
                    chq_bank,
                    _fmt_d(p.get("received_on")),
                    _fmt_d(p["effective_on"]),
                    p.get("state") or "EFFECTIVE",
                    ver_str,
                    _fmt_d(p.get("matched_statement_date")),
                    format_inr(Decimal(p["amount"])),
                    p.get("reference") or "",
                ]
            )
        for adj in inv.get("adjustments", []):
            pa_data.append(
                [
                    inv["invoice_number"],
                    f"Adjustment ({adj['kind']})",
                    "-",
                    "-",
                    _fmt_d(adj["effective_on"]),
                    "APPLIED",
                    "-",
                    "-",
                    format_inr(Decimal(adj["amount"])),
                    adj.get("reason") or "",
                ]
            )
    if len(pa_data) == 1:
        story.append(Paragraph("No effective payments or adjustments recorded.", styles["Normal"]))
    else:
        pa_table = Table(pa_data, repeatRows=1)
        pa_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#334155")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                    ("FONTSIZE", (0, 0), (-1, -1), 6),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                ]
            )
        )
        story.append(pa_table)

    disclaimer = (
        "Prepared from records entered by the supplier. Not legal advice. Check every figure before filing."
    )

    def _draw_footer(canvas, _doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.grey)
        canvas.drawString(14 * mm, 10 * mm, disclaimer)
        canvas.drawRightString(A4[0] - 14 * mm, 10 * mm, f"Page {canvas.getPageNumber()}")
        canvas.restoreState()

    doc.build(story, onFirstPage=_draw_footer, onLaterPages=_draw_footer)
    return buf.getvalue()


def build_claim_pack_zip(db: Session, claim: Claim) -> tuple[str, str, int, str]:
    """Build claim pack ZIP in memory, upload to storage, and return (key, sha256, size_bytes, manifest_sha256)."""
    settings = get_settings()
    max_bytes = settings.CLAIM_PACK_MAX_MB * 1024 * 1024
    if max_bytes <= 0:
        raise ClaimPackError("Claim pack exceeds CLAIM_PACK_MAX_MB limit")

    snapshot = claim.snapshot
    invoices_snap = snapshot["invoices"]
    invoice_ids = [uuid.UUID(inv["invoice_id"]) for inv in invoices_snap]
    inv_num_by_id = {inv["invoice_id"]: inv["invoice_number"] for inv in invoices_snap}

    unverified_rates = [r for r in snapshot.get("rates_used", []) if not r.get("verified")]

    # 1. Evidence documents
    docs = (
        db.execute(
            select(Document)
            .where(
                Document.business_id == claim.business_id,
                Document.invoice_id.in_(invoice_ids),
                Document.deleted_at.is_(None),
                Document.is_evidence.is_(True),
            )
            .order_by(Document.uploaded_at.asc())
        )
        .scalars()
        .all()
    )
    doc_hashes = [d.sha256 for d in docs]
    manifest_sha256 = _compute_manifest_sha256(doc_hashes)

    # 2. CSVs
    invoices_csv = _make_csv_bytes(
        [
            "invoice_number",
            "invoice_date",
            "acceptance_date",
            "acceptance_basis",
            "appointed_day",
            "interest_start",
            "taxable_value",
            "gst_amount",
            "total_amount",
            "total_paid",
            "total_adjustments",
            "total_interest_charged",
            "total_interest_paid",
            "balance_due",
            "eligibility",
            "limitation_status",
        ],
        [
            [
                inv["invoice_number"],
                inv["invoice_date"],
                inv.get("acceptance_date") or "",
                inv.get("acceptance_basis") or "",
                inv.get("appointed_day") or "",
                inv.get("interest_start") or "",
                inv["taxable_value"],
                inv["gst_amount"],
                inv["total_amount"],
                inv["total_paid"],
                inv["total_adjustments"],
                inv["total_interest_charged"],
                inv["total_interest_paid"],
                inv["balance_due"],
                inv["eligibility"]["eligibility"],
                inv["limitation"]["status"] if inv.get("limitation") else "",
            ]
            for inv in invoices_snap
        ],
    )

    interest_rows_flat: list[list[Any]] = []
    for inv in invoices_snap:
        working = inv.get("interest_working")
        if working:
            for r in working:
                interest_rows_flat.append(
                    [
                        inv["invoice_number"],
                        r["kind"],
                        r.get("period_start") or r["line_date"],
                        r.get("period_end") or r["line_date"],
                        r.get("bank_rate") or "",
                        r.get("annual_rate") or "",
                        r.get("interest_bearing_base") or "",
                        r["amount"],
                        r.get("applied_to_interest") or "",
                        r.get("applied_to_principal") or "",
                        ("partial" if r.get("is_partial") else "full")
                        if r["kind"] == "INTEREST"
                        else "",
                        r["principal_after"],
                        r["interest_unpaid_after"],
                        r["balance_after"],
                    ]
                )
        else:
            for r in inv.get("interest_rows", []):
                interest_rows_flat.append(
                    [
                        inv["invoice_number"],
                        "INTEREST",
                        r["period_start"],
                        r["period_end"],
                        r["bank_rate"],
                        r["annual_rate"],
                        r["opening_balance"],
                        r["interest"],
                        "",
                        "",
                        "partial" if r.get("is_partial") else "full",
                        "",
                        "",
                        r["closing_balance"],
                    ]
                )
    interest_csv = _make_csv_bytes(
        [
            "invoice_number",
            "row_type",
            "period_start",
            "period_end",
            "bank_rate",
            "annual_rate",
            "interest_bearing_base",
            "amount",
            "applied_to_interest",
            "applied_to_principal",
            "period_type",
            "principal_after",
            "interest_unpaid_after",
            "balance_after",
        ],
        interest_rows_flat,
    )

    pa_rows_flat: list[list[Any]] = []
    for inv in invoices_snap:
        for p in inv.get("payments", []):
            pa_rows_flat.append(
                [
                    inv["invoice_number"],
                    "payment",
                    p["mode"],
                    p.get("cheque_number") or "",
                    p.get("bank_name") or "",
                    p.get("received_on") or "",
                    p["effective_on"],
                    p.get("state") or "EFFECTIVE",
                    "yes" if p.get("verified") else "no",
                    p.get("verified_date") or "",
                    p.get("matched_statement_date") or "",
                    p["amount"],
                    p.get("reference") or "",
                ]
            )
        for adj in inv.get("adjustments", []):
            pa_rows_flat.append(
                [
                    inv["invoice_number"],
                    "adjustment",
                    adj["kind"],
                    "",
                    "",
                    "",
                    adj["effective_on"],
                    "APPLIED",
                    "",
                    "",
                    "",
                    adj["amount"],
                    adj.get("reason") or "",
                ]
            )
    pa_csv = _make_csv_bytes(
        [
            "invoice_number",
            "entry_type",
            "subtype",
            "cheque_number",
            "bank_name",
            "received_on",
            "effective_on",
            "state",
            "verified",
            "verified_date",
            "matched_statement_date",
            "amount",
            "reference_or_reason",
        ],
        pa_rows_flat,
    )

    acks = (
        db.execute(
            select(DebtAcknowledgement)
            .where(
                DebtAcknowledgement.business_id == claim.business_id,
                DebtAcknowledgement.invoice_id.in_(invoice_ids),
            )
            .order_by(DebtAcknowledgement.acknowledged_on.asc())
        )
        .scalars()
        .all()
    )
    acks_csv = _make_csv_bytes(
        ["invoice_number", "acknowledged_on", "kind", "document_id", "note"],
        [
            [
                inv_num_by_id.get(str(a.invoice_id), str(a.invoice_id)),
                a.acknowledged_on.isoformat(),
                a.kind,
                str(a.document_id) if a.document_id else "",
                a.note or "",
            ]
            for a in acks
        ],
    )

    sent_reminders = (
        db.execute(
            select(Reminder)
            .where(
                Reminder.business_id == claim.business_id,
                Reminder.invoice_id.in_(invoice_ids),
                Reminder.status == "sent",
            )
            .order_by(Reminder.sent_at.asc())
        )
        .scalars()
        .all()
    )
    reminder_log_csv = _make_csv_bytes(
        [
            "invoice_number",
            "step",
            "tone",
            "channel",
            "sent_at",
            "owner_confirmed_sent",
        ],
        [
            [
                inv_num_by_id.get(str(r.invoice_id), str(r.invoice_id)),
                r.step,
                r.tone,
                r.channel,
                r.sent_at.isoformat() if r.sent_at else "",
                "yes" if r.owner_confirmed_sent_at is not None else "no",
            ]
            for r in sent_reminders
        ],
    )

    # Timeline in date order
    timeline_entries: list[tuple[date, str, str, str]] = []
    acc_events = (
        db.execute(
            select(AcceptanceEvent).where(
                AcceptanceEvent.business_id == claim.business_id,
                AcceptanceEvent.invoice_id.in_(invoice_ids),
            )
        )
        .scalars()
        .all()
    )
    for ae in acc_events:
        timeline_entries.append(
            (
                ae.occurred_on,
                inv_num_by_id.get(str(ae.invoice_id), ""),
                f"acceptance:{ae.kind}",
                ae.note or ae.source,
            )
        )

    disputes = (
        db.execute(
            select(Dispute).where(
                Dispute.business_id == claim.business_id,
                Dispute.invoice_id.in_(invoice_ids),
            )
        )
        .scalars()
        .all()
    )
    for d in disputes:
        timeline_entries.append(
            (
                d.opened_on,
                inv_num_by_id.get(str(d.invoice_id), ""),
                "dispute:opened",
                f"Rs {format_inr(d.disputed_amount)} - {d.reason}",
            )
        )
        if d.resolved_on is not None:
            timeline_entries.append(
                (
                    d.resolved_on,
                    inv_num_by_id.get(str(d.invoice_id), ""),
                    f"dispute:resolved:{d.resolution}",
                    d.resolution_note or "",
                )
            )

    promises = (
        db.execute(
            select(Promise).where(
                Promise.business_id == claim.business_id,
                Promise.invoice_id.in_(invoice_ids),
            )
        )
        .scalars()
        .all()
    )
    for pr in promises:
        timeline_entries.append(
            (
                pr.promised_on,
                inv_num_by_id.get(str(pr.invoice_id), ""),
                "promise",
                pr.source,
            )
        )

    for r in sent_reminders:
        timeline_entries.append(
            (
                r.sent_at.date() if r.sent_at else r.as_of,
                inv_num_by_id.get(str(r.invoice_id), ""),
                f"reminder:{r.step}",
                f"{r.channel}/{r.tone}",
            )
        )

    for inv in invoices_snap:
        if inv.get("acceptance_basis"):
            timeline_entries.append(
                (
                    date.fromisoformat(inv["acceptance_date"] or inv["supply_date"]),
                    inv["invoice_number"],
                    "acceptance:basis",
                    inv["acceptance_basis"],
                )
            )
        for p in inv.get("payments", []):
            timeline_entries.append(
                (
                    date.fromisoformat(p["effective_on"]),
                    inv["invoice_number"],
                    f"payment:{p['mode']}",
                    f"Rs {format_inr(Decimal(p['amount']))}",
                )
            )

    timeline_entries.sort(key=lambda x: (x[0], x[1], x[2]))
    timeline_csv = _make_csv_bytes(
        ["date", "invoice_number", "event", "detail"],
        [[e[0].isoformat(), e[1], e[2], e[3]] for e in timeline_entries],
    )

    # 3. PDF & Checklist & README
    pdf_bytes = _build_pdf_bytes(snapshot, unverified_rates)

    rate_warn_txt = ""
    if unverified_rates:
        rate_warn_txt = (
            "\nWARNING: One or more bank rates used in this pack are unverified in interest_rates. "
            "Verify against official RBI notifications before filing.\n"
        )

    readme_txt = (
        "MSME PAYMENT COLLECTOR - CLAIM PACK\n"
        f"Claim ID: {claim.id}\n"
        f"As-of Date: {claim.as_of.isoformat()}\n"
        f"Evidence Manifest SHA-256: {manifest_sha256}\n\n"
        "Prepared from records entered by the supplier. Not legal advice. "
        "Check every figure before filing. The supplier files the application himself "
        "on the MSME ODR portal (odr.msme.gov.in).\n"
        f"{rate_warn_txt}"
    ).encode("utf-8")

    # VERIFY against the live portal
    filing_checklist = (
        "# MSME ODR portal (odr.msme.gov.in) Filing Checklist\n\n"
        "Check the live portal fields; they may change.\n"
        "The supplier files the application himself on the MSME ODR portal.\n\n"
        "1. Register or log in on the MSME ODR portal (odr.msme.gov.in) using your Udyam mobile/email OTP.\n"
        "2. Enter buyer details (legal name, GSTIN, mobile number, email address).\n"
        "3. Add each invoice from `invoices.csv` with acceptance date and due date.\n"
        "4. Upload `statement_of_account.pdf` and the supporting files from `evidence/`.\n"
        "5. Review all figures against your original records and submit the application.\n"
    ).encode("utf-8")

    # 4. Assemble ZIP + verify evidence files
    storage = get_storage_backend()
    evidence_entries: list[tuple[str, bytes]] = []
    evidence_index_rows: list[list[Any]] = []

    core_files: list[tuple[str, bytes]] = [
        ("README.txt", readme_txt),
        ("statement_of_account.pdf", pdf_bytes),
        ("invoices.csv", invoices_csv),
        ("interest_working.csv", interest_csv),
        ("payments_and_adjustments.csv", pa_csv),
        ("acknowledgements.csv", acks_csv),
        ("reminder_log.csv", reminder_log_csv),
        ("timeline.csv", timeline_csv),
        ("filing_checklist.md", filing_checklist),
    ]

    core_size = sum(len(data) for _, data in core_files)
    if core_size > max_bytes:
        raise ClaimPackError(
            f"Claim pack core files ({core_size} bytes) exceed CLAIM_PACK_MAX_MB ({settings.CLAIM_PACK_MAX_MB} MB)"
        )

    running_size = core_size
    for d in docs:
        included_flag = "no"
        if settings.CLAIM_INCLUDE_EVIDENCE_FILES:
            data = storage.get(d.storage_key)
            actual_hash = hashlib.sha256(data).hexdigest()
            if actual_hash != d.sha256:
                write_audit(
                    db,
                    business_id=claim.business_id,
                    actor_user_id=None,
                    action="document.integrity_error",
                    entity_type="document",
                    entity_id=d.id,
                    payload={"expected": d.sha256, "actual": actual_hash, "claim_id": str(claim.id)},
                )
                db.commit()
                raise ClaimPackError(
                    f"Evidence document integrity mismatch for {d.original_filename}"
                )
            if running_size + len(data) <= max_bytes:
                safe_name = f"{d.id}_{d.original_filename}"
                evidence_entries.append((f"evidence/{safe_name}", data))
                running_size += len(data)
                included_flag = "yes"
            else:
                included_flag = "not included, download separately"
        evidence_index_rows.append(
            [
                d.kind,
                d.original_filename,
                d.size_bytes,
                d.sha256,
                d.uploaded_at.isoformat(),
                included_flag,
            ]
        )

    evidence_index_csv = _make_csv_bytes(
        ["kind", "original_filename", "size_bytes", "sha256", "uploaded_at", "included"],
        evidence_index_rows,
    )
    if not docs:
        evidence_manifest_txt = (
            f"no evidence documents; manifest_sha256 is the hash of an empty list: {manifest_sha256}\n"
        ).encode("utf-8")
    else:
        evidence_manifest_txt = f"manifest_sha256: {manifest_sha256}\n".encode("utf-8")

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fname, content in core_files:
            zf.writestr(fname, content)
        zf.writestr("evidence_index.csv", evidence_index_csv)
        zf.writestr("evidence_manifest.txt", evidence_manifest_txt)
        for ename, edata in evidence_entries:
            zf.writestr(ename, edata)

    zip_bytes = zip_buf.getvalue()
    if len(zip_bytes) > max_bytes:
        raise ClaimPackError(
            f"Claim pack ({len(zip_bytes)} bytes) exceeds CLAIM_PACK_MAX_MB ({settings.CLAIM_PACK_MAX_MB} MB)"
        )

    pack_sha256 = hashlib.sha256(zip_bytes).hexdigest()
    pack_key = f"{claim.business_id}/claims/{claim.id}/{uuid.uuid4()}.zip"
    storage.put(pack_key, zip_bytes, "application/zip")
    return pack_key, pack_sha256, len(zip_bytes), manifest_sha256
