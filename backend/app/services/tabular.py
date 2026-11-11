"""Read an uploaded CSV or Excel (.xlsx) file into a list of row dicts.

Headers are normalised: "Student No" / "student_no" / " STUDENT-NO " all become
"student_no". Blank rows are skipped. Values are stripped strings.
"""
import csv
import io
import re
from datetime import date, datetime

from app.services.errors import ServiceError

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000


def _norm_header(h: object) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(h or "").strip().lower()).strip("_")


def _cell(v: object) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))  # Excel stores 52 as 52.0
    if isinstance(v, (datetime, date)):
        return v.strftime("%Y-%m-%d")
    return str(v).strip()


def read_table(filename: str, content: bytes) -> list[dict[str, str]]:
    if len(content) > MAX_BYTES:
        raise ServiceError("The file is larger than 5 MB. Split it into smaller files.", status_code=413)
    name = (filename or "").lower()
    if name.endswith(".xlsx"):
        rows = _read_xlsx(content)
    elif name.endswith(".csv") or name.endswith(".txt"):
        rows = _read_csv(content)
    else:
        raise ServiceError("Upload a .csv or .xlsx file.", status_code=415)

    if not rows:
        raise ServiceError("The file is empty.", status_code=422)
    header = [_norm_header(h) for h in rows[0]]
    if not any(header):
        raise ServiceError("The first row must contain column names.", status_code=422)
    out = []
    for raw in rows[1:]:
        values = [_cell(v) for v in raw]
        if not any(values):
            continue
        out.append({h: (values[i] if i < len(values) else "") for i, h in enumerate(header) if h})
    if len(out) > MAX_ROWS:
        raise ServiceError(f"The file has {len(out)} rows; the limit is {MAX_ROWS}.", status_code=413)
    return out


def _read_csv(content: bytes) -> list[list[str]]:
    try:
        text = content.decode("utf-8-sig")  # Excel's "CSV UTF-8" adds a BOM
    except UnicodeDecodeError as exc:
        raise ServiceError("Save the CSV as UTF-8 (in Excel: Save As → CSV UTF-8). Bangla text needs it.",
                           status_code=422) from exc
    sample = text[:2048]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    return list(csv.reader(io.StringIO(text), dialect))


def _read_xlsx(content: bytes) -> list[list[object]]:
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001 - any parse failure means a bad file
        raise ServiceError("This Excel file couldn't be read. Save it as .xlsx and try again.",
                           status_code=422) from exc
    ws = wb.worksheets[0]
    rows = [list(r) for r in ws.iter_rows(values_only=True)]
    wb.close()
    return rows
