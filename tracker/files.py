"""Evidence attachments (bonus): checking uploads and serving them back.

Rules: at most 3 files per step, 2 MB each. Allowed: PNG, JPEG, GIF, WebP, PDF and plain text.
The type is decided by the file's first bytes, not by its name or the browser's claim, so a
script renamed to .png is refused. SVG and HTML are never accepted (they can carry scripts).
Files are stored in the database: they survive restarts and the app keeps no local state.
"""
from dataclasses import dataclass

from flask import Blueprint, Response, abort
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from tracker import db
from tracker.auth import guard
from tracker.models import Attachment

bp = Blueprint("files", __name__)

MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_FILES_PER_STEP = 3

_SIGNATURES = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
    (b"%PDF-", "application/pdf"),
)


class UploadError(ValueError):
    pass


@dataclass
class Upload:
    filename: str
    content_type: str
    data: bytes


def sniff(data: bytes) -> str | None:
    """The real type of a file from its first bytes, or None if it is not allowed."""
    for signature, content_type in _SIGNATURES:
        if data.startswith(signature):
            return content_type
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    lowered = text.lstrip().lower()
    if "\x00" in text or lowered.startswith(("<", "<?xml", "<!doctype")):
        return None  # markup could run as a page; only plain notes and logs are allowed
    return "text/plain"


def read_upload(storage: FileStorage) -> Upload | None:
    """Check one uploaded file. None for an empty file input; UploadError if it breaks a rule."""
    if storage is None or not storage.filename:
        return None
    data = storage.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise UploadError(f"{storage.filename}: larger than {MAX_FILE_BYTES // (1024 * 1024)} MB.")
    if not data:
        raise UploadError(f"{storage.filename}: the file is empty.")
    content_type = sniff(data)
    if content_type is None:
        raise UploadError(f"{storage.filename}: only PNG, JPEG, GIF, WebP, PDF or plain text files.")
    name = secure_filename(storage.filename)[:120] or "evidence"
    return Upload(filename=name, content_type=content_type, data=data)


def read_uploads(files: list[FileStorage]) -> list[Upload]:
    uploads = [u for u in (read_upload(f) for f in files) if u is not None]
    if len(uploads) > MAX_FILES_PER_STEP:
        raise UploadError(f"At most {MAX_FILES_PER_STEP} files per step.")
    return uploads


@bp.get("/attachments/<int:aid>")
def download(aid):
    attachment = db().get(Attachment, aid)
    if attachment is None:
        abort(404)
    guard(attachment.step_result.run.test_case.project, "view")
    # Raster images may show in the page; everything else is downloaded, never opened as a page.
    disposition = "inline" if attachment.is_image else "attachment"
    response = Response(attachment.data, mimetype=attachment.content_type)
    response.headers["Content-Disposition"] = f'{disposition}; filename="{attachment.filename}"'
    response.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    response.headers["Cache-Control"] = "private, max-age=300"
    return response
