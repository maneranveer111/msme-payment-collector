import csv
import hashlib
import io
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import BusinessContext, get_business_context, require_role
from app.core.audit import write_audit
from app.core.invoice_helpers import compute_financial_year
from app.db.session import get_db
from app.models.buyer import Buyer
from app.models.import_batch import ImportBatch
from app.models.invoice import Invoice
from app.schemas.invoice import InvoiceCreate
from app.schemas.invoice_import import ImportRowResult, InvoiceImportResponse

router = APIRouter(prefix="/businesses/{business_id}/invoices", tags=["invoice-import"])

_CSV_COLUMNS = [
    "invoice_number",
    "invoice_date",
    "buyer_gstin",
    "buyer_name",
    "supply_date",
    "delivery_date",
    "contract_date",
    "po_number",
    "po_date",
    "activity",
    "taxable_value",
    "gst_amount",
    "total_amount",
    "has_written_agreement",
    "agreed_days",
    "notes",
]

_MAX_CSV_BYTES = 1024 * 1024  # 1 MB
_MAX_CSV_ROWS = 500
_FORMULA_PREFIXES = ("=", "+", "-", "@")


def _parse_date(raw: str, field_name: str) -> date:
    s = raw.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"{field_name} must be YYYY-MM-DD or DD/MM/YYYY")


def _parse_money(raw: str, field_name: str) -> Decimal:
    cleaned = raw.strip().replace(",", "")
    try:
        return Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError(f"{field_name} is not a valid number") from exc


def _parse_bool(raw: str, field_name: str) -> bool:
    val = raw.strip().lower()
    if val in {"true", "yes", "1"}:
        return True
    if val in {"false", "no", "0", ""}:
        return False
    raise ValueError(f"{field_name} must be true/false/yes/no/1/0")


@router.get("/import-template")
def get_import_template(
    _ctx: BusinessContext = Depends(get_business_context),
) -> Response:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(_CSV_COLUMNS)
    writer.writerow(
        [
            "INV-2026-001",
            "01/08/2026",
            "24ABCDE1234F1Z5",
            "ABC Industries",
            "01/08/2026",
            "01/08/2026",
            "15/07/2026",
            "PO-101",
            "15/07/2026",
            "manufacturing",
            "1,00,000.00",
            "18,000.00",
            "1,18,000.00",
            "yes",
            "45",
            "Example row",
        ]
    )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="invoice_import_template.csv"'
        },
    )


@router.post("/import", response_model=InvoiceImportResponse)
async def import_invoices_csv(
    dry_run: bool = Query(default=True),
    file: UploadFile = File(...),
    ctx: BusinessContext = Depends(require_role("owner", "staff", "accountant")),
    db: Session = Depends(get_db),
) -> InvoiceImportResponse:
    raw_bytes = await file.read(_MAX_CSV_BYTES + 1)
    if len(raw_bytes) > _MAX_CSV_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="CSV file exceeds maximum size of 1 MB",
        )
    if len(raw_bytes) == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="CSV file is empty",
        )

    file_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    if not dry_run:
        existing_batch = db.execute(
            select(ImportBatch.id).where(
                ImportBatch.business_id == ctx.business.id,
                ImportBatch.sha256 == file_sha256,
            )
        ).scalar_one_or_none()
        if existing_batch is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This CSV file has already been imported",
            )

    try:
        text_content = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="CSV file must be UTF-8 encoded",
        ) from exc

    reader = csv.DictReader(io.StringIO(text_content))
    if not reader.fieldnames:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="CSV file has no header row",
        )

    rows = list(reader)
    if len(rows) > _MAX_CSV_ROWS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"CSV exceeds maximum of {_MAX_CSV_ROWS} rows",
        )

    # Preload active buyers & active invoice keys for this business
    buyers = (
        db.execute(
            select(Buyer).where(
                Buyer.business_id == ctx.business.id,
                Buyer.archived_at.is_(None),
            )
        )
        .scalars()
        .all()
    )
    buyers_by_gstin = {b.gstin.upper(): b for b in buyers if b.gstin}
    buyers_by_name = {b.name.strip().lower(): b for b in buyers}

    existing_active_keys = {
        (fy, num)
        for fy, num in db.execute(
            select(Invoice.financial_year, Invoice.invoice_number).where(
                Invoice.business_id == ctx.business.id,
                Invoice.cancelled_at.is_(None),
            )
        ).all()
    }

    seen_in_file: set[tuple[str, str]] = set()
    results: list[ImportRowResult] = []
    valid_invoices: list[Invoice] = []

    for idx, row in enumerate(rows, start=1):
        errors: list[str] = []

        # Reject extra unmapped columns and spreadsheet formula cells
        if None in row and row[None]:
            errors.append("Row has more columns than header")
        for col, cell in row.items():
            if col is None:
                continue
            if cell is not None:
                stripped = cell.strip()
                if stripped.startswith(_FORMULA_PREFIXES):
                    errors.append(
                        f"Column '{col}' starts with a disallowed formula character '{stripped[0]}'"
                    )

        gstin_val = (row.get("buyer_gstin") or "").strip().upper()
        name_val = (row.get("buyer_name") or "").strip().lower()
        buyer = buyers_by_gstin.get(gstin_val) if gstin_val else None
        if buyer is None and name_val:
            buyer = buyers_by_name.get(name_val)
        if buyer is None:
            errors.append("Unknown buyer (no matching GSTIN or exact buyer_name)")

        inv_date: date | None = None
        supply_dt: date | None = None
        delivery_dt: date | None = None
        contract_dt: date | None = None
        po_dt: date | None = None

        try:
            inv_date = _parse_date(row.get("invoice_date") or "", "invoice_date")
        except ValueError as e:
            errors.append(str(e))
        try:
            supply_dt = _parse_date(row.get("supply_date") or "", "supply_date")
        except ValueError as e:
            errors.append(str(e))
        if (row.get("delivery_date") or "").strip():
            try:
                delivery_dt = _parse_date(row["delivery_date"], "delivery_date")
            except ValueError as e:
                errors.append(str(e))
        if (row.get("contract_date") or "").strip():
            try:
                contract_dt = _parse_date(row["contract_date"], "contract_date")
            except ValueError as e:
                errors.append(str(e))
        if (row.get("po_date") or "").strip():
            try:
                po_dt = _parse_date(row["po_date"], "po_date")
            except ValueError as e:
                errors.append(str(e))

        taxable: Decimal | None = None
        gst: Decimal = Decimal("0.00")
        total: Decimal | None = None
        try:
            taxable = _parse_money(row.get("taxable_value") or "", "taxable_value")
        except ValueError as e:
            errors.append(str(e))
        if (row.get("gst_amount") or "").strip():
            try:
                gst = _parse_money(row["gst_amount"], "gst_amount")
            except ValueError as e:
                errors.append(str(e))
        if (row.get("total_amount") or "").strip():
            try:
                total = _parse_money(row["total_amount"], "total_amount")
            except ValueError as e:
                errors.append(str(e))

        has_written = False
        try:
            has_written = _parse_bool(
                row.get("has_written_agreement") or "", "has_written_agreement"
            )
        except ValueError as e:
            errors.append(str(e))

        agreed_days: int | None = None
        if (row.get("agreed_days") or "").strip():
            try:
                agreed_days = int(row["agreed_days"].strip())
            except ValueError:
                errors.append("agreed_days must be an integer")

        if not errors and buyer is not None and inv_date is not None and supply_dt is not None and taxable is not None:
            try:
                schema_obj = InvoiceCreate(
                    buyer_id=buyer.id,
                    invoice_number=(row.get("invoice_number") or "").strip(),
                    invoice_date=inv_date,
                    po_number=(row.get("po_number") or "").strip() or None,
                    po_date=po_dt,
                    contract_date=contract_dt,
                    supply_date=supply_dt,
                    delivery_date=delivery_dt,
                    activity=(row.get("activity") or "").strip().lower(),  # type: ignore[arg-type]
                    taxable_value=taxable,
                    gst_amount=gst,
                    total_amount=total,
                    has_written_agreement=has_written,
                    agreed_days=agreed_days,
                    notes=(row.get("notes") or "").strip() or None,
                )
                fy = compute_financial_year(schema_obj.invoice_date)
                key = (fy, schema_obj.invoice_number)
                if key in seen_in_file:
                    errors.append(
                        f"Duplicate invoice_number '{schema_obj.invoice_number}' in FY {fy} within CSV"
                    )
                elif key in existing_active_keys:
                    errors.append(
                        f"Active invoice '{schema_obj.invoice_number}' already exists in FY {fy}"
                    )
                else:
                    seen_in_file.add(key)
                    assert schema_obj.total_amount is not None
                    valid_invoices.append(
                        Invoice(
                            business_id=ctx.business.id,
                            buyer_id=schema_obj.buyer_id,
                            invoice_number=schema_obj.invoice_number,
                            invoice_date=schema_obj.invoice_date,
                            financial_year=fy,
                            po_number=schema_obj.po_number,
                            po_date=schema_obj.po_date,
                            contract_date=schema_obj.contract_date,
                            supply_date=schema_obj.supply_date,
                            delivery_date=schema_obj.delivery_date or schema_obj.supply_date,
                            activity=schema_obj.activity,
                            taxable_value=schema_obj.taxable_value,
                            gst_amount=schema_obj.gst_amount,
                            total_amount=schema_obj.total_amount,
                            has_written_agreement=schema_obj.has_written_agreement,
                            agreed_days=schema_obj.agreed_days,
                            notes=schema_obj.notes,
                            created_by=ctx.user.id,
                        )
                    )
            except ValidationError as ve:
                for err in ve.errors():
                    errors.append(err.get("msg", "Validation error"))

        results.append(ImportRowResult(row=idx, ok=len(errors) == 0, errors=errors))

    error_rows = sum(1 for r in results if not r.ok)
    valid_rows = len(results) - error_rows

    if dry_run:
        return InvoiceImportResponse(
            dry_run=True,
            total_rows=len(results),
            valid_rows=valid_rows,
            error_rows=error_rows,
            imported_count=0,
            results=results,
        )

    if error_rows > 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": "CSV import aborted because one or more rows have errors",
                "results": [r.model_dump() for r in results if not r.ok],
            },
        )

    for inv in valid_invoices:
        db.add(inv)
    batch = ImportBatch(
        business_id=ctx.business.id,
        filename=(file.filename or "import.csv")[:150],
        sha256=file_sha256,
        row_count=len(valid_invoices),
        created_by=ctx.user.id,
    )
    db.add(batch)
    db.flush()

    write_audit(
        db,
        business_id=ctx.business.id,
        actor_user_id=ctx.user.id,
        action="invoices.imported",
        entity_type="import_batch",
        entity_id=batch.id,
        payload={"row_count": len(valid_invoices), "sha256": file_sha256},
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Duplicate import batch or invoice number conflict",
        ) from exc

    return InvoiceImportResponse(
        dry_run=False,
        total_rows=len(results),
        valid_rows=valid_rows,
        error_rows=0,
        imported_count=len(valid_invoices),
        results=results,
    )
