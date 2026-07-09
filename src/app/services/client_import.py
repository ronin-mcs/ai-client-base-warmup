import csv
import io

from fastapi import Request
from starlette.datastructures import UploadFile


class ClientImportError(ValueError):
    pass


def is_multipart_request(request: Request) -> bool:
    return request.headers.get("content-type", "").startswith("multipart/form-data")


async def read_phone_numbers_from_request(request: Request) -> list[str]:
    content_type = request.headers.get("content-type", "")

    if content_type.startswith("multipart/form-data"):
        form = await request.form()
        file = form.get("file")
        if not isinstance(file, UploadFile):
            raise ClientImportError("CSV file field 'file' is required")

        content = await file.read()
        return read_phone_numbers_from_csv(content)

    if content_type.startswith("application/json"):
        payload = await request.json()
        phone_numbers = payload.get("phone_numbers")
        if not isinstance(phone_numbers, list):
            raise ClientImportError("phone_numbers must be a list")
        return [str(phone_number) for phone_number in phone_numbers]

    raise ClientImportError("Unsupported content type")


async def read_campaign_id_from_request(request: Request) -> int | None:
    content_type = request.headers.get("content-type", "")

    if content_type.startswith("multipart/form-data"):
        form = await request.form()
        raw_campaign_id = form.get("campaign_id")
    elif content_type.startswith("application/json"):
        payload = await request.json()
        raw_campaign_id = payload.get("campaign_id")
    else:
        raise ClientImportError("Unsupported content type")

    if raw_campaign_id in (None, ""):
        return None

    try:
        campaign_id = int(str(raw_campaign_id))
    except ValueError as exc:
        raise ClientImportError("campaign_id must be an integer") from exc

    if campaign_id <= 0:
        raise ClientImportError("campaign_id must be greater than 0")

    return campaign_id


async def read_force_new_campaign_from_request(request: Request) -> bool:
    content_type = request.headers.get("content-type", "")

    if content_type.startswith("multipart/form-data"):
        form = await request.form()
        raw_value = form.get("force_new_campaign")
    elif content_type.startswith("application/json"):
        payload = await request.json()
        raw_value = payload.get("force_new_campaign")
    else:
        raise ClientImportError("Unsupported content type")

    if raw_value in (None, ""):
        return False

    if isinstance(raw_value, bool):
        return raw_value

    normalized = str(raw_value).strip().lower()
    if normalized in {"true", "1", "yes", "y"}:
        return True
    if normalized in {"false", "0", "no", "n"}:
        return False

    raise ClientImportError("force_new_campaign must be boolean")


def read_phone_numbers_from_csv(content: bytes) -> list[str]:
    text = content.decode("utf-8-sig")
    sample = text[:2048]

    dialect = _detect_dialect(sample)

    has_header = _has_header(sample)
    reader = csv.reader(io.StringIO(text), dialect)

    rows = list(reader)
    if not rows:
        raise ClientImportError("CSV file is empty")

    phone_column_index = 0
    data_rows = rows

    if has_header:
        header = [column.strip().lower() for column in rows[0]]
        data_rows = rows[1:]
        phone_column_index = _find_phone_column_index(header)

    phone_numbers = []
    for row in data_rows:
        if not row:
            continue
        if phone_column_index >= len(row):
            continue

        phone_number = row[phone_column_index].strip()
        if phone_number:
            phone_numbers.append(phone_number)

    if not phone_numbers:
        raise ClientImportError("CSV file does not contain phone numbers")

    return phone_numbers


def _has_header(sample: str) -> bool:
    first_line = sample.splitlines()[0].lower() if sample.splitlines() else ""
    if "phone" in first_line or "номер" in first_line or "телефон" in first_line:
        return True

    if not any(delimiter in sample for delimiter in [",", ";", "\t"]):
        return False

    try:
        return csv.Sniffer().has_header(sample)
    except csv.Error:
        return False


def _detect_dialect(sample: str) -> csv.Dialect:
    if not any(delimiter in sample for delimiter in [",", ";", "\t"]):
        return csv.excel

    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        return csv.excel


def _find_phone_column_index(header: list[str]) -> int:
    possible_names = {"phone_number", "phone", "telephone", "number", "номер", "телефон"}

    for index, column in enumerate(header):
        if column in possible_names:
            return index

    return 0
