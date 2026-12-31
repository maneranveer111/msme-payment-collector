import re
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import BusinessContext, get_business_context, require_role
from app.core.audit import write_audit
from app.core.config import get_settings
from app.core.invoice_helpers import (
    compute_financial_year,
    compute_invoice_eligibility,
    open_disputed_amount_for_invoice,
    today_ist,
)
from app.core.payment_helpers import (
    compute_bulk_invoice_snapshots,
    compute_bulk_invoice_statuses,
    compute_invoice_ledger_bundle,
    invoice_write_off_and_claim_flags,
)
from app.core.rates_loader import load_rate_table
from app.db.session import get_db
from app.domain.interest import PartialPeriodMethod, compute_interest_schedule
from app.domain.lifecycle import derive_status
from app.domain.limitation import compute_limitation
from app.domain.reminders import PromiseStatus, promise_status
from app.jobs.handlers import _paid_after_promise, _pending_realisation_for_invoice
from app.models.buyer import Buyer
from app.models.claim import DebtAcknowledgement
from app.models.invoice import Invoice
from app.models.reminder import Promise
from app.schemas.invoice import (
    EligibilitySummary,
    InterestRowResponse,
    InterestScheduleResponse,
    InterestWorkingRowResponse,
    InvoiceCancelRequest,
    InvoiceCreate,
    InvoiceListResponse,
    InvoiceResponse,
    InvoiceSummaryResponse,
    InvoiceUpdate,
    LimitationSummary,
    OpenPromiseSummary,
)

router = APIRouter(prefix="/businesses/{business_id}/invoices", tags=["invoices"])


def _get_invoice_or_404(
    db: Session, business_id: uuid.UUID, invoice_id: uuid.UUID
) -> Invoice:
    inv = db.execute(
        select(Invoice).where(
            Invoice.id == invoice_id,
            Invoice.business_id == business_id,
        )
    ).scalar_one_or_none()
    if inv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invoice not found",
        )
    return inv


def _ensure_buyer_in_business(
    db: Session, business_id: uuid.UUID, buyer_id: uuid.UUID
) -> Buyer:
    buyer = db.execute(
        select(Buyer).where(
            Buyer.id == buyer_id,
            Buyer.business_id == business_id,
        )
    ).scalar_one_or_none()
    if buyer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Buyer not found in this business",
        )
    return buyer


@router.post(
    "",
    response_model=InvoiceResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_invoice(
    payload: InvoiceCreate,
    ctx: BusinessContext = Depends(require_role("owner", "staff", "accountant")),
    db: Session = Depends(get_db),
) -> InvoiceResponse:
    _ensure_buyer_in_business(db, ctx.business.id, payload.buyer_id)
    fy = compute_financial_year(payload.invoice_date)

    dup = db.execute(
        select(Invoice.id).where(
            Invoice.business_id == ctx.business.id,
            Invoice.financial_year == fy,
            Invoice.invoice_number == payload.invoice_number,
            Invoice.cancelled_at.is_(None),
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"An active invoice with number '{payload.invoice_number}' already exists in FY {fy}",
        )

    assert payload.total_amount is not None
    invoice = Invoice(
        business_id=ctx.business.id,
        buyer_id=payload.buyer_id,
        invoice_number=payload.invoice_number,
        invoice_date=payload.invoice_date,
        financial_year=fy,
        po_number=payload.po_number,
        po_date=payload.po_date,
        contract_date=payload.contract_date,
        supply_date=payload.supply_date,
        delivery_date=payload.delivery_date or payload.supply_date,
        activity=payload.activity,
        taxable_value=payload.taxable_value,
        gst_amount=payload.gst_amount,
        total_amount=payload.total_amount,
        has_written_agreement=payload.has_written_agreement,
        agreed_days=payload.agreed_days,
        notes=payload.notes,
        created_by=ctx.user.id,
    )
    db.add(invoice)
    db.flush()

    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="invoice.created",
        entity_type="invoice",
        entity_id=invoice.id,
        payload={
            "invoice_number": invoice.invoice_number,
            "financial_year": invoice.financial_year,
            "total_amount": str(invoice.total_amount),
        },
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Duplicate invoice number in financial year or invalid buyer reference",
        ) from exc
    db.refresh(invoice)
    resp = InvoiceResponse.model_validate(invoice)
    resp.status = "DRAFT"
    return resp


@router.get("", response_model=InvoiceListResponse)
def list_invoices(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    buyer_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    financial_year: str | None = Query(default=None, max_length=16),
    search: str | None = Query(default=None, max_length=100),
    ctx: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> InvoiceListResponse:
    filters = [Invoice.business_id == ctx.business.id]
    if buyer_id is not None:
        filters.append(Invoice.buyer_id == buyer_id)
    if financial_year:
        filters.append(Invoice.financial_year == financial_year.strip())
    if search and search.strip():
        filters.append(Invoice.invoice_number.ilike(f"%{search.strip()}%"))

    all_matching = (
        db.execute(
            select(Invoice)
            .where(*filters)
            .order_by(Invoice.invoice_date.desc(), Invoice.created_at.desc())
        )
        .scalars()
        .all()
    )

    as_of = today_ist()
    snapshot_map = compute_bulk_invoice_snapshots(db, ctx.business.id, list(all_matching), as_of)
    enriched: list[InvoiceResponse] = []
    for inv in all_matching:
        st_str, warn_msg, bal_due = snapshot_map[inv.id]
        if status_filter and st_str != status_filter.strip().upper():
            continue
        item = InvoiceResponse.model_validate(inv)
        item.status = st_str
        item.needs_review_warning = warn_msg
        item.balance_due = bal_due
        enriched.append(item)

    total = len(enriched)
    paged = enriched[offset : offset + limit]
    return InvoiceListResponse(items=paged, total=total, limit=limit, offset=offset)

   
@router.get("/{invoice_id}", response_model=InvoiceResponse)
def get_invoice(
    invoice_id: uuid.UUID,
    ctx: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> InvoiceResponse:
    inv = _get_invoice_or_404(db, ctx.business.id, invoice_id)
    snapshot_map = compute_bulk_invoice_snapshots(db, ctx.business.id, [inv], today_ist())
    st_str, warn_msg, bal_due = snapshot_map[inv.id]
    resp = InvoiceResponse.model_validate(inv)
    resp.status = st_str
    resp.needs_review_warning = warn_msg
    resp.balance_due = bal_due
    return resp


@router.patch("/{invoice_id}", response_model=InvoiceResponse)
def update_invoice(
    invoice_id: uuid.UUID,
    payload: InvoiceUpdate,
    ctx: BusinessContext = Depends(require_role("owner", "staff", "accountant")),
    db: Session = Depends(get_db),
) -> InvoiceResponse:
    inv = _get_invoice_or_404(db, ctx.business.id, invoice_id)
    if inv.cancelled_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cancelled invoices cannot be edited",
        )

    updates = payload.model_dump(exclude_unset=True)
    if inv.confirmed_at is not None:
        disallowed = set(updates.keys()) - {"notes", "po_number"}
        if disallowed:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Confirmed invoices can only update notes or po_number; use /amend to change other fields",
            )
    else:
        if "buyer_id" in updates and updates["buyer_id"] is not None:
            _ensure_buyer_in_business(db, ctx.business.id, updates["buyer_id"])

        new_taxable = updates.get("taxable_value", inv.taxable_value)
        new_gst = updates.get("gst_amount", inv.gst_amount)
        if new_gst is None:
            new_gst = Decimal("0.00")
        expected_total = new_taxable + new_gst

        if "total_amount" in updates and updates["total_amount"] is not None:
            if updates["total_amount"] != expected_total:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="total_amount must equal taxable_value + gst_amount",
                )
        elif any(k in updates for k in ("taxable_value", "gst_amount")):
            updates["total_amount"] = expected_total

        new_written = updates.get("has_written_agreement", inv.has_written_agreement)
        new_agreed = updates.get("agreed_days", inv.agreed_days)
        if new_written and new_agreed is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="agreed_days is required when has_written_agreement is true",
            )

        if "invoice_date" in updates and updates["invoice_date"] is not None:
            updates["financial_year"] = compute_financial_year(updates["invoice_date"])

        if "delivery_date" in updates and updates["delivery_date"] is None:
            updates["delivery_date"] = updates.get("supply_date", inv.supply_date)

    for field, value in updates.items():
        setattr(inv, field, value)
    inv.updated_at = datetime.now(timezone.utc)

    if updates:
        write_audit(
            db,
            business_id=ctx.business.id,
            actor_user_id=ctx.user.id,
            action="invoice.updated",
            entity_type="invoice",
            entity_id=inv.id,
            payload={"updated_fields": sorted(updates.keys())},
        )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Duplicate invoice number in financial year",
        ) from exc
    db.refresh(inv)
    st_str, warn_msg = compute_bulk_invoice_statuses(
        db, ctx.business.id, [inv], today_ist()
    )[inv.id]
    resp = InvoiceResponse.model_validate(inv)
    resp.status = st_str
    resp.needs_review_warning = warn_msg
    return resp


@router.post("/{invoice_id}/confirm", response_model=InvoiceResponse)
def confirm_invoice(
    invoice_id: uuid.UUID,
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> InvoiceResponse:
    inv = _get_invoice_or_404(db, ctx.business.id, invoice_id)
    if inv.cancelled_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cancelled invoices cannot be confirmed",
        )
    if inv.confirmed_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Invoice is already confirmed",
        )

    elig, reasons = compute_invoice_eligibility(ctx.business, inv)
    now = datetime.now(timezone.utc)

    if inv.supersedes_invoice_id is not None:
        old_inv = db.execute(
            select(Invoice).where(
                Invoice.id == inv.supersedes_invoice_id,
                Invoice.business_id == ctx.business.id,
            )
        ).scalar_one_or_none()
        stripped_number = re.sub(r"-AMEND-[A-Za-z0-9]{4}$", "", inv.invoice_number)
        if old_inv is not None and old_inv.cancelled_at is None:
            old_inv.cancelled_at = now
            old_inv.cancelled_reason = f"superseded by {stripped_number}"
            old_inv.updated_at = now
            db.flush()
            write_audit(
                db,
                business_id=ctx.business.id,
                actor_user_id=ctx.user.id,
                action="invoice.cancelled",
                entity_type="invoice",
                entity_id=old_inv.id,
                payload={"reason": old_inv.cancelled_reason},
            )
        if stripped_number != inv.invoice_number:
            collision = db.execute(
                select(Invoice.id).where(
                    Invoice.business_id == ctx.business.id,
                    Invoice.financial_year == inv.financial_year,
                    Invoice.invoice_number == stripped_number,
                    Invoice.cancelled_at.is_(None),
                    Invoice.id != inv.id,
                )
            ).scalar_one_or_none()
            if collision is not None:
                db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Cannot reuse invoice number '{stripped_number}' because another active invoice already uses it in FY {inv.financial_year}",
                )
            inv.invoice_number = stripped_number

    inv.confirmed_at = now
    inv.confirmed_by = ctx.user.id
    inv.eligibility_at_confirmation = {
        "eligibility": elig.value,
        "reasons": reasons,
    }
    inv.updated_at = now

    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="invoice.confirmed",
        entity_type="invoice",
        entity_id=inv.id,
        payload={"eligibility": elig.value},
    )
    db.commit()
    db.refresh(inv)
    st_str, warn_msg = compute_bulk_invoice_statuses(
        db, ctx.business.id, [inv], today_ist()
    )[inv.id]
    resp = InvoiceResponse.model_validate(inv)
    resp.status = st_str
    resp.needs_review_warning = warn_msg
    return resp


@router.post("/{invoice_id}/cancel", response_model=InvoiceResponse)
def cancel_invoice(
    invoice_id: uuid.UUID,
    payload: InvoiceCancelRequest,
    ctx: BusinessContext = Depends(require_role("owner")),
    db: Session = Depends(get_db),
) -> InvoiceResponse:
    inv = _get_invoice_or_404(db, ctx.business.id, invoice_id)
    if inv.cancelled_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Invoice is already cancelled",
        )

    now = datetime.now(timezone.utc)
    inv.cancelled_at = now
    inv.cancelled_reason = payload.reason
    inv.updated_at = now

    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="invoice.cancelled",
        entity_type="invoice",
        entity_id=inv.id,
        payload={"reason": payload.reason},
    )
    db.commit()
    db.refresh(inv)
    resp = InvoiceResponse.model_validate(inv)
    resp.status = "CANCELLED"
    return resp


@router.post(
    "/{invoice_id}/amend",
    response_model=InvoiceResponse,
    status_code=status.HTTP_201_CREATED,
)
def amend_invoice(
    invoice_id: uuid.UUID,
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> InvoiceResponse:
    old_inv = _get_invoice_or_404(db, ctx.business.id, invoice_id)
    if old_inv.cancelled_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cancelled invoices cannot be amended",
        )

    new_inv = Invoice(
        business_id=ctx.business.id,
        buyer_id=old_inv.buyer_id,
        invoice_number=f"{old_inv.invoice_number}-AMEND-{uuid.uuid4().hex[:4].upper()}",
        invoice_date=old_inv.invoice_date,
        financial_year=old_inv.financial_year,
        po_number=old_inv.po_number,
        po_date=old_inv.po_date,
        contract_date=old_inv.contract_date,
        supply_date=old_inv.supply_date,
        delivery_date=old_inv.delivery_date,
        activity=old_inv.activity,
        taxable_value=old_inv.taxable_value,
        gst_amount=old_inv.gst_amount,
        total_amount=old_inv.total_amount,
        has_written_agreement=old_inv.has_written_agreement,
        agreed_days=old_inv.agreed_days,
        notes=old_inv.notes,
        supersedes_invoice_id=old_inv.id,
        created_by=ctx.user.id,
    )
    db.add(new_inv)
    db.flush()

    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="invoice.amended",
        entity_type="invoice",
        entity_id=new_inv.id,
        payload={"supersedes_invoice_id": str(old_inv.id)},
    )
    db.commit()
    db.refresh(new_inv)
    resp = InvoiceResponse.model_validate(new_inv)
    resp.status = "DRAFT"
    return resp


@router.get("/{invoice_id}/summary", response_model=InvoiceSummaryResponse)
def get_invoice_summary(
    invoice_id: uuid.UUID,
    as_of: date | None = Query(default=None),
    ctx: BusinessContext = Depends(get_business_context),
    db: Session = Depends(get_db),
) -> InvoiceSummaryResponse:
    inv = _get_invoice_or_404(db, ctx.business.id, invoice_id)
    effective_as_of = as_of or today_ist()
    settings = get_settings()

    elig, reasons = compute_invoice_eligibility(ctx.business, inv)
    open_disputed = open_disputed_amount_for_invoice(db, ctx.business.id, inv.id)
    undisputed_amount = max(Decimal("0.00"), inv.total_amount - open_disputed)
    reminders_paused = open_disputed > Decimal("0.00")

    try:
        bundle = compute_invoice_ledger_bundle(db, inv, as_of=effective_as_of)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    acc_date = bundle.acceptance_date
    app_day = bundle.appointed_day
    int_start = bundle.interest_start
    principal = bundle.principal_base
    partial_method = PartialPeriodMethod(bundle.partial_period_method)

    if bundle.ledger is not None:
        principal_remaining = bundle.ledger.principal_remaining
        interest_unpaid_total = bundle.ledger.interest_unpaid_total
        balance_due = bundle.ledger.balance_due
    else:
        principal_remaining = bundle.principal_base
        interest_unpaid_total = Decimal("0.00")
        balance_due = max(Decimal("0.00"), inv.total_amount - bundle.total_paid - bundle.total_adjustments)

    written_off, claim_filed = invoice_write_off_and_claim_flags(
        db, ctx.business.id, inv.id
    )
    status_val = derive_status(
        confirmed=inv.confirmed_at is not None,
        cancelled=inv.cancelled_at is not None,
        acceptance_date=acc_date,
        appointed_day=app_day,
        as_of=effective_as_of,
        balance_due=balance_due,
        paid_total=bundle.total_paid,
        has_open_dispute=open_disputed > Decimal("0.00"),
        written_off=written_off,
        claim_filed=claim_filed,
    )

    schedule_resp: InterestScheduleResponse | None = None
    if int_start is not None and inv.cancelled_at is None:
        rate_table = load_rate_table(db)
        try:
            schedule = compute_interest_schedule(
                principal=principal,
                interest_start_date=int_start,
                as_of_date=effective_as_of,
                rate_table=rate_table,
                partial_method=partial_method,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc

        schedule_resp = InterestScheduleResponse(
            rows=[
                InterestRowResponse(
                    period_start=r.period_start,
                    period_end=r.period_end,
                    bank_rate=r.bank_rate,
                    annual_rate=r.annual_rate,
                    opening_balance=r.opening_balance,
                    interest=r.interest,
                    closing_balance=r.closing_balance,
                    is_partial=r.is_partial,
                )
                for r in schedule.rows
            ],
            total_interest=schedule.total_interest,
            closing_balance=schedule.closing_balance,
        )

    inv_resp = InvoiceResponse.model_validate(inv)
    inv_resp.status = status_val.value

    open_promise_summary: OpenPromiseSummary | None = None
    paused_reasons: list[str] = []
    if open_disputed > Decimal("0.00"):
        paused_reasons.append("dispute")

    active_promises = (
        db.execute(
            select(Promise)
            .where(
                Promise.business_id == ctx.business.id,
                Promise.invoice_id == inv.id,
                Promise.cancelled_at.is_(None),
            )
            .order_by(Promise.promised_on.desc())
        )
        .scalars()
        .all()
    )
    for pr in active_promises:
        paid_after = _paid_after_promise(db, ctx.business.id, inv.id, pr.created_at)
        p_stat = promise_status(
            promised_on=pr.promised_on,
            balance_at_promise=pr.balance_at_promise,
            promised_amount=pr.promised_amount,
            paid_after_promise=paid_after,
            as_of=effective_as_of,
        )
        if p_stat == PromiseStatus.OPEN:
            open_promise_summary = OpenPromiseSummary(
                id=pr.id,
                promised_on=pr.promised_on,
                promised_amount=pr.promised_amount,
                status=p_stat.value,
            )
            paused_reasons.append("promise")
            break

    if _pending_realisation_for_invoice(db, ctx.business.id, inv.id) > Decimal("0.00"):
        paused_reasons.append("pending_cheque")

    limitation_summary: LimitationSummary | None = None
    if app_day is not None and inv.cancelled_at is None:
        last_ack_date = db.execute(
            select(func.max(DebtAcknowledgement.acknowledged_on)).where(
                DebtAcknowledgement.business_id == ctx.business.id,
                DebtAcknowledgement.invoice_id == inv.id,
            )
        ).scalar_one_or_none()
        lim = compute_limitation(
            appointed_day=app_day,
            last_payment_date=bundle.last_payment_date,
            last_acknowledgement_date=last_ack_date,
            as_of=effective_as_of,
            years=settings.LIMITATION_YEARS,
        )
        limitation_summary = LimitationSummary(
            start_date=lim.start_date,
            expiry_date=lim.expiry_date,
            days_left=lim.days_left,
            status=lim.status.value,
        )

    working_rows: list[InterestWorkingRowResponse] = []
    if bundle.ledger is not None:
        working_rows = [
            InterestWorkingRowResponse(
                kind=ln.kind,
                line_date=ln.line_date,
                period_start=ln.period_start,
                period_end=ln.period_end,
                bank_rate=ln.bank_rate,
                annual_rate=ln.annual_rate,
                interest_bearing_base=ln.interest_bearing_base,
                amount=ln.amount,
                is_partial=ln.is_partial,
                applied_to_interest=ln.applied_to_interest,
                applied_to_principal=ln.applied_to_principal,
                principal_after=ln.principal_after,
                interest_unpaid_after=ln.interest_unpaid_after,
                balance_after=ln.balance_after,
            )
            for ln in bundle.ledger.lines
        ]

    return InvoiceSummaryResponse(
        invoice=inv_resp,
        as_of=effective_as_of,
        status=status_val.value,
        eligibility=EligibilitySummary(eligibility=elig.value, reasons=reasons),
        acceptance_date=acc_date,
        appointed_day=app_day,
        agreed_days=inv.agreed_days,
        agreed_days_capped=bool(
            inv.has_written_agreement and inv.agreed_days is not None and inv.agreed_days > 45
        ),
        interest_start=int_start,
        interest_principal=principal,
        interest_includes_gst=settings.INTEREST_INCLUDES_GST,
        partial_period_method=partial_method.value,
        open_disputed_amount=open_disputed,
        undisputed_amount=undisputed_amount,
        reminders_paused_for_disputed_amount=reminders_paused,
        open_promise=open_promise_summary,
        reminders_paused_reasons=paused_reasons,
        principal_remaining=principal_remaining,
        interest_unpaid_total=interest_unpaid_total,
        balance_due=balance_due,
        total_paid=bundle.total_paid,
        verified_paid_total=bundle.verified_paid_total,
        unverified_paid_total=bundle.unverified_paid_total,
        limitation=limitation_summary,
        interest_schedule=schedule_resp,
        interest_working=working_rows,
    )
