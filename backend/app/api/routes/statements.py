import hashlib
import json
import uuid
from dataclasses import asdict
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import BusinessContext, require_role
from app.core.audit import write_audit
from app.core.config import get_settings
from app.core.payment_helpers import (
    DerivedPaymentState,
    compute_invoice_ledger_bundle,
    derive_payment_status,
    get_payment_allocated_total,
)
from app.core.storage import get_storage_backend
from app.db.session import get_db
from app.domain.matching import PaymentCandidate, StatementCredit, suggest_matches
from app.domain.statement_parser import ColumnMapping, parse_statement
from app.models.buyer import Buyer
from app.models.document import Document
from app.models.invoice import Invoice
from app.models.payment import Payment, PaymentAllocation, PaymentEvent
from app.models.statement import (
    BankAccount,
    StatementRow,
    StatementRowDecision,
    StatementUpload,
)
from app.schemas.statement import (
    BankAccountCreate,
    BankAccountResponse,
    BankAccountUpdate,
    ColumnMappingSchema,
    CreatePaymentFromRowRequest,
    ExtractedRefSchema,
    IgnoreRowRequest,
    MatchRowRequest,
    PreviewRowSchema,
    PurgeFileRequest,
    RedactResponse,
    StatementDecisionResponse,
    StatementPreviewResponse,
    StatementRowListResponse,
    StatementRowResponse,
    StatementUploadResponse,
    SuggestionSchema,
)

router = APIRouter(tags=["statements"])


def _decode_statement_bytes(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def _parse_optional_mapping(mapping_json: str | None) -> ColumnMapping | None:
    if not mapping_json or not mapping_json.strip():
        return None
    try:
        data = json.loads(mapping_json)
        return ColumnMapping(**data)
    except (json.JSONDecodeError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invalid mapping JSON",
        ) from exc


def _row_state_from_decisions(
    row: StatementRow, decisions: list[StatementRowDecision]
) -> tuple[str, uuid.UUID | None]:
    if row.credit <= Decimal("0.00"):
        return "not_applicable", None
    if not decisions:
        return "unmatched", None
    latest = decisions[-1]
    if latest.decision in ("matched", "created_payment"):
        return "matched", latest.payment_id
    if latest.decision == "ignored":
        return "ignored", None
    return "unmatched", None


def _build_payment_candidates(
    db: Session, business_id: uuid.UUID
) -> list[PaymentCandidate]:
    rows = db.execute(
        select(Payment, Buyer.name)
        .join(Buyer, Buyer.id == Payment.buyer_id)
        .where(Payment.business_id == business_id)
    ).all()
    if not rows:
        return []
    pids = [p.id for p, _ in rows]
    events = (
        db.execute(
            select(PaymentEvent).where(
                PaymentEvent.business_id == business_id,
                PaymentEvent.payment_id.in_(pids),
            )
        )
        .scalars()
        .all()
    )
    events_by_pid: dict[uuid.UUID, list[PaymentEvent]] = {}
    for ev in events:
        events_by_pid.setdefault(ev.payment_id, []).append(ev)

    candidates: list[PaymentCandidate] = []
    for p, buyer_name in rows:
        info = derive_payment_status(p, events_by_pid.get(p.id, []))
        eff_or_rec = info.effective_on or p.received_on
        candidates.append(
            PaymentCandidate(
                payment_id=p.id,
                buyer_id=p.buyer_id,
                buyer_name=buyer_name,
                mode=p.mode,
                amount=p.amount,
                effective_or_received_on=eff_or_rec,
                reference=p.reference,
                cheque_number=p.cheque_number,
                is_verified=info.verified,
                state=info.state.value,
            )
        )
    return candidates


def _infer_mode_from_row(row: StatementRow) -> str:
    kinds = {str(r.get("kind", "")).lower() for r in (row.extracted_refs or [])}
    narr = row.narration.upper()
    if "upi" in kinds or "UPI" in narr:
        return "upi"
    if "cheque" in kinds or any(k in narr for k in ("CHQ", "CHEQUE", "CLG")):
        return "cheque"
    if any(k in kinds for k in ("neft", "rtgs", "imps")) or any(
        k in narr for k in ("NEFT", "RTGS", "IMPS")
    ):
        return "neft_rtgs"
    return "other"


# ---------------------------------------------------------------------------
# Bank Accounts (owner, accountant)
# ---------------------------------------------------------------------------


@router.post(
    "/businesses/{business_id}/bank-accounts",
    response_model=BankAccountResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_bank_account(
    payload: BankAccountCreate,
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> BankAccount:
    acc = BankAccount(
        business_id=ctx.business.id,
        label=payload.label,
        bank_name=payload.bank_name,
        account_last4=payload.account_last4,
        created_by=ctx.user.id,
    )
    db.add(acc)
    db.flush()
    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="bank_account.created",
        entity_type="bank_account",
        entity_id=acc.id,
        payload={"label": acc.label, "account_last4": acc.account_last4},
    )
    db.commit()
    db.refresh(acc)
    return acc


@router.get(
    "/businesses/{business_id}/bank-accounts",
    response_model=list[BankAccountResponse],
)
def list_bank_accounts(
    include_archived: bool = False,
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> list[BankAccount]:
    filters = [BankAccount.business_id == ctx.business.id]
    if not include_archived:
        filters.append(BankAccount.archived_at.is_(None))
    return list(
        db.execute(
            select(BankAccount).where(*filters).order_by(BankAccount.created_at.asc())
        )
        .scalars()
        .all()
    )


@router.patch(
    "/businesses/{business_id}/bank-accounts/{account_id}",
    response_model=BankAccountResponse,
)
def update_bank_account(
    account_id: uuid.UUID,
    payload: BankAccountUpdate,
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> BankAccount:
    acc = db.execute(
        select(BankAccount).where(
            BankAccount.id == account_id,
            BankAccount.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if acc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Bank account not found",
        )
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(acc, field, value)
    db.commit()
    db.refresh(acc)
    return acc


@router.delete(
    "/businesses/{business_id}/bank-accounts/{account_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def archive_bank_account(
    account_id: uuid.UUID,
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> Response:
    acc = db.execute(
        select(BankAccount).where(
            BankAccount.id == account_id,
            BankAccount.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if acc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Bank account not found",
        )
    if acc.archived_at is None:
        acc.archived_at = datetime.now(timezone.utc)
        write_audit(
            db,
            business_id=ctx.business.id,
            actor_user_id=ctx.user.id,
            action="bank_account.archived",
            entity_type="bank_account",
            entity_id=acc.id,
            payload={"label": acc.label},
        )
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Statements Preview & Import (owner, accountant)
# ---------------------------------------------------------------------------


@router.post(
    "/businesses/{business_id}/statements/preview",
    response_model=StatementPreviewResponse,
)
async def preview_statement(
    file: UploadFile = File(...),
    mapping: str | None = Form(default=None),
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
) -> StatementPreviewResponse:
    settings = get_settings()
    max_bytes = settings.STATEMENT_MAX_MB * 1024 * 1024
    raw = await file.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Statement exceeds {settings.STATEMENT_MAX_MB} MB limit",
        )
    parsed = parse_statement(_decode_statement_bytes(raw), _parse_optional_mapping(mapping))
    if len(parsed.rows) > settings.STATEMENT_MAX_ROWS:
        raise HTTPException(
            status_code=status.HTTP_422_CONTENT_UNPROCESSABLE
            if hasattr(status, "HTTP_422_CONTENT_UNPROCESSABLE")
            else 422,
            detail=f"Statement exceeds {settings.STATEMENT_MAX_ROWS} rows limit",
        )
    return StatementPreviewResponse(
        detected_mapping=ColumnMappingSchema(**asdict(parsed.detected_mapping))
        if parsed.detected_mapping
        else None,
        rows=[
            PreviewRowSchema(
                row_no=r.row_no,
                txn_date=r.txn_date,
                narration=r.narration,
                debit=r.debit,
                credit=r.credit,
                balance=r.balance,
                reference=r.reference,
                extracted_refs=[
                    ExtractedRefSchema(kind=er.kind, value=er.value)
                    for er in r.extracted_refs
                ],
            )
            for r in parsed.rows[:20]
        ],
        warnings=parsed.warnings,
        rows_total=len(parsed.rows),
    )


@router.post(
    "/businesses/{business_id}/statements/import",
    response_model=StatementUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def import_statement(
    bank_account_id: uuid.UUID = Form(...),
    file: UploadFile = File(...),
    mapping: str | None = Form(default=None),
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> StatementUpload:
    acc = db.execute(
        select(BankAccount).where(
            BankAccount.id == bank_account_id,
            BankAccount.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if acc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Bank account not found",
        )

    settings = get_settings()
    max_bytes = settings.STATEMENT_MAX_MB * 1024 * 1024
    raw = await file.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Statement exceeds {settings.STATEMENT_MAX_MB} MB limit",
        )
    if len(raw) == 0:
        raise HTTPException(
            status_code=422,
            detail="Statement file is empty",
        )

    file_sha256 = hashlib.sha256(raw).hexdigest()
    dup_upload = db.execute(
        select(StatementUpload.id).where(
            StatementUpload.business_id == ctx.business.id,
            StatementUpload.file_sha256 == file_sha256,
        )
    ).scalar_one_or_none()
    if dup_upload is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This statement file has already been imported",
        )

    parsed = parse_statement(_decode_statement_bytes(raw), _parse_optional_mapping(mapping))
    if len(parsed.rows) > settings.STATEMENT_MAX_ROWS:
        raise HTTPException(
            status_code=422,
            detail=f"Statement exceeds {settings.STATEMENT_MAX_ROWS} rows limit",
        )

    safe_name = (file.filename or "statement.csv").replace("\\", "/").split("/")[-1][:150]
    storage_key = f"{ctx.business.id}/statements/{uuid.uuid4()}"
    storage = get_storage_backend()
    storage.put(storage_key, raw, "text/csv")

    doc = Document(
        business_id=ctx.business.id,
        invoice_id=None,
        kind="statement",
        original_filename=safe_name,
        content_type="text/csv",
        size_bytes=len(raw),
        sha256=file_sha256,
        storage_key=storage_key,
        is_evidence=False,
        uploaded_by=ctx.user.id,
    )
    db.add(doc)
    db.flush()

    existing_keys = {
        k[0]
        for k in db.execute(
            select(StatementRow.dedupe_key).where(
                StatementRow.business_id == ctx.business.id,
                StatementRow.bank_account_id == acc.id,
            )
        ).all()
    }

    new_rows: list[StatementRow] = []
    rows_dup = 0
    for pr in parsed.rows:
        if pr.dedupe_key in existing_keys:
            rows_dup += 1
            continue
        existing_keys.add(pr.dedupe_key)
        new_rows.append(
            StatementRow(
                business_id=ctx.business.id,
                bank_account_id=acc.id,
                row_no=pr.row_no,
                txn_date=pr.txn_date,
                narration=pr.narration,
                debit=pr.debit,
                credit=pr.credit,
                balance=pr.balance,
                reference=pr.reference,
                extracted_refs=[
                    {"kind": er.kind, "value": er.value} for er in pr.extracted_refs
                ],
                dedupe_key=pr.dedupe_key,
            )
        )

    dates = [r.txn_date for r in parsed.rows]
    upload = StatementUpload(
        business_id=ctx.business.id,
        bank_account_id=acc.id,
        document_id=doc.id,
        file_sha256=file_sha256,
        filename=safe_name,
        period_from=min(dates) if dates else None,
        period_to=max(dates) if dates else None,
        rows_total=len(parsed.rows),
        rows_new=len(new_rows),
        rows_duplicate=rows_dup,
        rows_warning=len(parsed.warnings),
        mapping=asdict(parsed.detected_mapping) if parsed.detected_mapping else None,
        created_by=ctx.user.id,
    )
    db.add(upload)
    db.flush()

    for sr in new_rows:
        sr.upload_id = upload.id
        db.add(sr)

    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="statement.imported",
        entity_type="statement_upload",
        entity_id=upload.id,
        payload={
            "bank_account_id": str(acc.id),
            "rows_total": upload.rows_total,
            "rows_new": upload.rows_new,
            "rows_duplicate": upload.rows_duplicate,
            "rows_warning": upload.rows_warning,
        },
    )
    db.commit()
    db.refresh(upload)
    return upload


@router.get(
    "/businesses/{business_id}/statements",
    response_model=list[StatementUploadResponse],
)
def list_statements(
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> list[StatementUpload]:
    return list(
        db.execute(
            select(StatementUpload)
            .where(StatementUpload.business_id == ctx.business.id)
            .order_by(StatementUpload.created_at.desc())
        )
        .scalars()
        .all()
    )


@router.get(
    "/businesses/{business_id}/statements/{upload_id}/rows",
    response_model=StatementRowListResponse,
)
def list_statement_rows(
    upload_id: uuid.UUID,
    direction: str | None = Query(default=None),
    state: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> StatementRowListResponse:
    upload = db.execute(
        select(StatementUpload.id).where(
            StatementUpload.id == upload_id,
            StatementUpload.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if upload is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Statement upload not found",
        )

    filters = [
        StatementRow.business_id == ctx.business.id,
        StatementRow.upload_id == upload_id,
    ]
    if direction == "credit":
        filters.append(StatementRow.credit > Decimal("0.00"))
    elif direction == "debit":
        filters.append(StatementRow.debit > Decimal("0.00"))
    if search and search.strip():
        term = f"%{search.strip()}%"
        filters.append(
            or_(
                StatementRow.narration.ilike(term),
                StatementRow.reference.ilike(term),
            )
        )

    rows = (
        db.execute(
            select(StatementRow)
            .where(*filters)
            .order_by(StatementRow.row_no.asc())
        )
        .scalars()
        .all()
    )
    row_ids = [r.id for r in rows]
    decisions_by_row: dict[uuid.UUID, list[StatementRowDecision]] = {}
    if row_ids:
        decs = (
            db.execute(
                select(StatementRowDecision)
                .where(
                    StatementRowDecision.business_id == ctx.business.id,
                    StatementRowDecision.row_id.in_(row_ids),
                )
                .order_by(StatementRowDecision.decided_at.asc())
            )
            .scalars()
            .all()
        )
        for d in decs:
            decisions_by_row.setdefault(d.row_id, []).append(d)

    filtered: list[tuple[StatementRow, str, uuid.UUID | None]] = []
    for r in rows:
        r_state, matched_pid = _row_state_from_decisions(r, decisions_by_row.get(r.id, []))
        if state and r_state != state.strip().lower():
            continue
        filtered.append((r, r_state, matched_pid))

    total = len(filtered)
    page = filtered[offset : offset + limit]

    # Compute suggestions once per request over the business's candidate payments
    has_unmatched_credit = any(s == "unmatched" for _, s, _ in page)
    candidates = _build_payment_candidates(db, ctx.business.id) if has_unmatched_credit else []

    items: list[StatementRowResponse] = []
    for r, r_state, matched_pid in page:
        suggs: list[SuggestionSchema] = []
        if r_state == "unmatched" and r.credit > Decimal("0.00"):
            refs_tuple = tuple(
                str(er.get("value", "")) for er in (r.extracted_refs or []) if er.get("value")
            )
            if r.reference:
                refs_tuple = refs_tuple + (r.reference,)
            sc = StatementCredit(
                row_id=r.id,
                txn_date=r.txn_date,
                amount=r.credit,
                narration=r.narration,
                refs=refs_tuple,
            )
            suggs = [
                SuggestionSchema(
                    payment_id=s.payment_id,
                    score=s.score,
                    reasons=list(s.reasons),
                    ambiguous=s.ambiguous,
                )
                for s in suggest_matches(sc, candidates)
            ]

        items.append(
            StatementRowResponse(
                id=r.id,
                upload_id=r.upload_id,
                bank_account_id=r.bank_account_id,
                row_no=r.row_no,
                txn_date=r.txn_date,
                narration=r.narration,
                debit=r.debit,
                credit=r.credit,
                balance=r.balance,
                reference=r.reference,
                extracted_refs=list(r.extracted_refs or []),
                state=r_state,
                matched_payment_id=matched_pid,
                suggestions=suggs,
                redacted_at=r.redacted_at,
            )
        )

    return StatementRowListResponse(items=items, total=total, limit=limit, offset=offset)


def _get_row_or_404(
    db: Session, business_id: uuid.UUID, row_id: uuid.UUID
) -> StatementRow:
    row = db.execute(
        select(StatementRow).where(
            StatementRow.id == row_id,
            StatementRow.business_id == business_id,
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Statement row not found",
        )
    return row


def _get_row_decisions(
    db: Session, business_id: uuid.UUID, row_id: uuid.UUID
) -> list[StatementRowDecision]:
    return list(
        db.execute(
            select(StatementRowDecision)
            .where(
                StatementRowDecision.business_id == business_id,
                StatementRowDecision.row_id == row_id,
            )
            .order_by(StatementRowDecision.decided_at.asc())
        )
        .scalars()
        .all()
    )


@router.post(
    "/businesses/{business_id}/statement-rows/{row_id}/match",
    response_model=StatementDecisionResponse,
    status_code=status.HTTP_201_CREATED,
)
def match_statement_row(
    row_id: uuid.UUID,
    payload: MatchRowRequest,
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> StatementRowDecision:
    row = _get_row_or_404(db, ctx.business.id, row_id)
    if row.credit <= Decimal("0.00"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only credit rows can be matched to payments",
        )
    decs = _get_row_decisions(db, ctx.business.id, row.id)
    r_state, _ = _row_state_from_decisions(row, decs)
    if r_state == "matched":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Statement row is already matched",
        )

    pmt = db.execute(
        select(Payment).where(
            Payment.id == payload.payment_id,
            Payment.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if pmt is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Payment not found",
        )
    if pmt.amount != row.credit:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Payment amount ({pmt.amount}) does not equal credit amount ({row.credit})",
        )

    # Ensure payment is not already matched to another row
    existing_pmt_match = db.execute(
        select(StatementRowDecision.id).where(
            StatementRowDecision.payment_id == pmt.id,
            StatementRowDecision.decision.in_(("matched", "created_payment")),
        )
    ).scalar_one_or_none()
    if existing_pmt_match is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Payment is already matched to a statement row",
        )

    pevents = list(
        db.execute(
            select(PaymentEvent).where(
                PaymentEvent.business_id == ctx.business.id,
                PaymentEvent.payment_id == pmt.id,
            )
        )
        .scalars()
        .all()
    )
    info = derive_payment_status(pmt, pevents)
    if info.verified:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Payment is already verified",
        )
    if info.state in (DerivedPaymentState.BOUNCED, DerivedPaymentState.REVERSED):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot match a {info.state.value} payment",
        )

    # Compute match score for audit/decision record
    buyer_name = (
        db.execute(select(Buyer.name).where(Buyer.id == pmt.buyer_id)).scalar_one()
    )
    cand = PaymentCandidate(
        payment_id=pmt.id,
        buyer_id=pmt.buyer_id,
        buyer_name=buyer_name,
        mode=pmt.mode,
        amount=pmt.amount,
        effective_or_received_on=info.effective_on or pmt.received_on,
        reference=pmt.reference,
        cheque_number=pmt.cheque_number,
        is_verified=info.verified,
        state=info.state.value,
    )
    refs_tuple = tuple(
        str(er.get("value", "")) for er in (row.extracted_refs or []) if er.get("value")
    )
    if row.reference:
        refs_tuple = refs_tuple + (row.reference,)
    sc = StatementCredit(
        row_id=row.id,
        txn_date=row.txn_date,
        amount=row.credit,
        narration=row.narration,
        refs=refs_tuple,
    )
    sugg_list = suggest_matches(sc, [cand])
    score_val = sugg_list[0].score if sugg_list else 0
    reasons_val = list(sugg_list[0].reasons) if sugg_list else []

    # Advance cheque state if needed, then verify (# VERIFY: cleared before cheque_date -> 409)
    if pmt.mode == "cheque":
        if pmt.cheque_date is not None and row.txn_date < pmt.cheque_date:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Post-dated cheque cannot clear on {row.txn_date} before cheque_date ({pmt.cheque_date})",
            )
        if info.state == DerivedPaymentState.RECEIVED:
            db.add(
                PaymentEvent(
                    business_id=ctx.business.id,
                    payment_id=pmt.id,
                    kind="deposited",
                    occurred_on=row.txn_date,
                    note="auto from statement",
                    created_by=ctx.user.id,
                )
            )
        if info.state in (DerivedPaymentState.RECEIVED, DerivedPaymentState.DEPOSITED):
            db.add(
                PaymentEvent(
                    business_id=ctx.business.id,
                    payment_id=pmt.id,
                    kind="cleared",
                    occurred_on=row.txn_date,
                    note="auto from statement",
                    created_by=ctx.user.id,
                )
            )

    db.add(
        PaymentEvent(
            business_id=ctx.business.id,
            payment_id=pmt.id,
            kind="verified",
            occurred_on=row.txn_date,
            method="bank_statement",
            reference=str(row.id),
            note=payload.note,
            created_by=ctx.user.id,
        )
    )

    decision = StatementRowDecision(
        business_id=ctx.business.id,
        row_id=row.id,
        decision="matched",
        payment_id=pmt.id,
        score=score_val,
        reasons=reasons_val,
        note=payload.note,
        decided_by=ctx.user.id,
    )
    db.add(decision)
    db.flush()

    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="statement_row.matched",
        entity_type="statement_row_decision",
        entity_id=decision.id,
        payload={
            "row_id": str(row.id),
            "payment_id": str(pmt.id),
            "score": score_val,
        },
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Row or payment is already matched",
        ) from exc
    db.refresh(decision)
    return decision


@router.post(
    "/businesses/{business_id}/statement-rows/{row_id}/create-payment",
    response_model=StatementDecisionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_payment_from_row(
    row_id: uuid.UUID,
    payload: CreatePaymentFromRowRequest,
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> StatementRowDecision:
    row = _get_row_or_404(db, ctx.business.id, row_id)
    if row.credit <= Decimal("0.00"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only credit rows can create a payment",
        )
    decs = _get_row_decisions(db, ctx.business.id, row.id)
    r_state, _ = _row_state_from_decisions(row, decs)
    if r_state == "matched":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Statement row is already matched",
        )

    buyer = db.execute(
        select(Buyer).where(
            Buyer.id == payload.buyer_id,
            Buyer.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if buyer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Buyer not found in this business",
        )

    mode = payload.mode or _infer_mode_from_row(row)
    best_ref = row.reference
    if not best_ref and row.extracted_refs:
        best_ref = str(row.extracted_refs[0].get("value", "")) or None

    pmt = Payment(
        business_id=ctx.business.id,
        buyer_id=buyer.id,
        mode=mode,
        amount=row.credit,
        received_on=row.txn_date,
        reference=best_ref,
        cheque_number=(best_ref or "STMT") if mode == "cheque" else None,
        created_by=ctx.user.id,
    )
    db.add(pmt)
    db.flush()

    if mode == "cheque":
        db.add(
            PaymentEvent(
                business_id=ctx.business.id,
                payment_id=pmt.id,
                kind="deposited",
                occurred_on=row.txn_date,
                note="auto from statement",
                created_by=ctx.user.id,
            )
        )
        db.add(
            PaymentEvent(
                business_id=ctx.business.id,
                payment_id=pmt.id,
                kind="cleared",
                occurred_on=row.txn_date,
                note="auto from statement",
                created_by=ctx.user.id,
            )
        )

    db.add(
        PaymentEvent(
            business_id=ctx.business.id,
            payment_id=pmt.id,
            kind="verified",
            occurred_on=row.txn_date,
            method="bank_statement",
            reference=str(row.id),
            created_by=ctx.user.id,
        )
    )
    db.flush()

    if payload.allocate == "auto":
        remaining = pmt.amount - get_payment_allocated_total(db, ctx.business.id, pmt.id)
        invoices = (
            db.execute(
                select(Invoice)
                .where(
                    Invoice.business_id == ctx.business.id,
                    Invoice.buyer_id == buyer.id,
                    Invoice.confirmed_at.is_not(None),
                    Invoice.cancelled_at.is_(None),
                )
                .with_for_update()
            )
            .scalars()
            .all()
        )
        candidates = []
        for inv in invoices:
            try:
                bundle = compute_invoice_ledger_bundle(db, inv, as_of=row.txn_date)
            except ValueError:
                continue
            if bundle.ledger is None or bundle.ledger.balance_due <= Decimal("0.00"):
                continue
            candidates.append(
                (bundle.appointed_day or inv.invoice_date, inv.invoice_date, inv, bundle.ledger.balance_due)
            )
        candidates.sort(key=lambda t: (t[0], t[1]))
        for _, _, inv, bal_due in candidates:
            if remaining <= Decimal("0.00"):
                break
            take = min(remaining, bal_due)
            db.add(
                PaymentAllocation(
                    business_id=ctx.business.id,
                    payment_id=pmt.id,
                    invoice_id=inv.id,
                    amount=take,
                    created_by=ctx.user.id,
                )
            )
            remaining -= take

    decision = StatementRowDecision(
        business_id=ctx.business.id,
        row_id=row.id,
        decision="created_payment",
        payment_id=pmt.id,
        score=100,
        reasons=["Created payment from statement row"],
        decided_by=ctx.user.id,
    )
    db.add(decision)
    db.flush()

    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="statement_row.created_payment",
        entity_type="statement_row_decision",
        entity_id=decision.id,
        payload={
            "row_id": str(row.id),
            "payment_id": str(pmt.id),
            "allocate": payload.allocate,
        },
    )
    db.commit()
    db.refresh(decision)
    return decision


@router.post(
    "/businesses/{business_id}/statement-rows/{row_id}/ignore",
    response_model=StatementDecisionResponse,
    status_code=status.HTTP_201_CREATED,
)
def ignore_statement_row(
    row_id: uuid.UUID,
    payload: IgnoreRowRequest,
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> StatementRowDecision:
    row = _get_row_or_404(db, ctx.business.id, row_id)
    decs = _get_row_decisions(db, ctx.business.id, row.id)
    r_state, _ = _row_state_from_decisions(row, decs)
    if r_state == "matched":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Matched rows cannot be ignored; reverse the payment instead",
        )

    decision = StatementRowDecision(
        business_id=ctx.business.id,
        row_id=row.id,
        decision="ignored",
        note=payload.reason,
        decided_by=ctx.user.id,
    )
    db.add(decision)
    db.flush()
    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="statement_row.ignored",
        entity_type="statement_row_decision",
        entity_id=decision.id,
        payload={"row_id": str(row.id)},
    )
    db.commit()
    db.refresh(decision)
    return decision


@router.post(
    "/businesses/{business_id}/statement-rows/{row_id}/unignore",
    response_model=StatementDecisionResponse,
    status_code=status.HTTP_201_CREATED,
)
def unignore_statement_row(
    row_id: uuid.UUID,
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> StatementRowDecision:
    row = _get_row_or_404(db, ctx.business.id, row_id)
    decs = _get_row_decisions(db, ctx.business.id, row.id)
    r_state, _ = _row_state_from_decisions(row, decs)
    if r_state == "matched":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Matched rows cannot be unignored",
        )

    decision = StatementRowDecision(
        business_id=ctx.business.id,
        row_id=row.id,
        decision="unignored",
        decided_by=ctx.user.id,
    )
    db.add(decision)
    db.flush()
    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="statement_row.unignored",
        entity_type="statement_row_decision",
        entity_id=decision.id,
        payload={"row_id": str(row.id)},
    )
    db.commit()
    db.refresh(decision)
    return decision


@router.delete(
    "/businesses/{business_id}/statements/{upload_id}/file",
    status_code=status.HTTP_204_NO_CONTENT,
)
def purge_statement_file(
    upload_id: uuid.UUID,
    payload: PurgeFileRequest,
    ctx: BusinessContext = Depends(require_role("owner", "accountant")),
    db: Session = Depends(get_db),
) -> Response:
    upload = db.execute(
        select(StatementUpload).where(
            StatementUpload.id == upload_id,
            StatementUpload.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if upload is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Statement upload not found",
        )

    now = datetime.now(timezone.utc)
    if upload.document_id is not None:
        doc = db.execute(
            select(Document).where(
                Document.id == upload.document_id,
                Document.business_id == ctx.business.id,
            )
        ).scalar_one_or_none()
        if doc is not None:
            storage = get_storage_backend()
            storage.delete(doc.storage_key)
            if doc.deleted_at is None:
                doc.deleted_at = now
                doc.deleted_reason = "statement_purge"

    upload.file_purged_at = now
    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="statement.file_purged",
        entity_type="statement_upload",
        entity_id=upload.id,
        payload={"upload_id": str(upload.id), "reason": payload.reason[:200]},
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/businesses/{business_id}/statements/{upload_id}/redact-unmatched",
    response_model=RedactResponse,
)
def redact_unmatched_rows(
    upload_id: uuid.UUID,
    ctx: BusinessContext = Depends(require_role("owner")),
    db: Session = Depends(get_db),
) -> RedactResponse:
    upload = db.execute(
        select(StatementUpload.id).where(
            StatementUpload.id == upload_id,
            StatementUpload.business_id == ctx.business.id,
        )
    ).scalar_one_or_none()
    if upload is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Statement upload not found",
        )

    matched_row_ids = {
        r[0]
        for r in db.execute(
            select(StatementRowDecision.row_id).where(
                StatementRowDecision.business_id == ctx.business.id,
                StatementRowDecision.decision.in_(("matched", "created_payment")),
            )
        ).all()
    }
    rows = (
        db.execute(
            select(StatementRow).where(
                StatementRow.business_id == ctx.business.id,
                StatementRow.upload_id == upload_id,
                StatementRow.redacted_at.is_(None),
            )
        )
        .scalars()
        .all()
    )
    now = datetime.now(timezone.utc)
    count = 0
    for r in rows:
        if r.id in matched_row_ids:
            continue
        r.narration = "[removed]"
        r.redacted_at = now
        count += 1

    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="statement.unmatched_redacted",
        entity_type="statement_upload",
        entity_id=upload_id,
        payload={"upload_id": str(upload_id), "redacted_count": count},
    )
    db.commit()
    return RedactResponse(redacted_count=count)
