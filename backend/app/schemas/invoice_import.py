from pydantic import BaseModel


class ImportRowResult(BaseModel):
    row: int
    ok: bool
    errors: list[str]


class InvoiceImportResponse(BaseModel):
    dry_run: bool
    total_rows: int
    valid_rows: int
    error_rows: int
    imported_count: int
    results: list[ImportRowResult]
