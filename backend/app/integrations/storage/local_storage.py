import hashlib
from pathlib import Path
import re
import uuid

from app.core.config import settings


SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


class FileValidationError(ValueError):
    """Raised when an uploaded file fails extension, size, or readability validation."""


def validate_upload(filename: str, content: bytes) -> tuple[str, str]:
    """Validate uploaded bytes and extension; return (extension, sha256_hex)."""
    if not filename:
        raise FileValidationError("Filename is required.")
    ext = Path(filename).suffix.lower()
    if ext not in settings.allowed_extensions:
        raise FileValidationError(
            f"Unsupported file type '{ext}'. Allowed: {', '.join(settings.allowed_extensions)}"
        )
    if not content:
        raise FileValidationError("Uploaded file is empty (0 bytes).")
    if len(content) > settings.max_upload_bytes:
        raise FileValidationError(f"File exceeds maximum limit of {settings.max_upload_bytes // (1024 * 1024)} MB.")

    # Basic magic-byte / structure sanity checks (malware & unreadable-file defense)
    if ext == ".pdf" and not content.lstrip().startswith(b"%PDF"):
        raise FileValidationError("File claims to be PDF but lacks valid %PDF header.")
    if ext == ".png" and not content.startswith(b"\x89PNG\r\n\x1a\n"):
        raise FileValidationError("Invalid PNG image signature.")
    if ext in {".jpg", ".jpeg"} and not content.startswith(b"\xff\xd8"):
        raise FileValidationError("Invalid JPEG image signature.")
    if ext == ".webp" and not (content.startswith(b"RIFF") and b"WEBP" in content[:16]):
        raise FileValidationError("Invalid WEBP image signature.")

    checksum = hashlib.sha256(content).hexdigest()
    return ext, checksum


def save_firm_file(firm_id: str, client_id: str, filename: str, content: bytes) -> Path:
    """Persist file inside a firm-and-client isolated storage directory."""
    safe_base = SAFE_NAME_RE.sub("_", Path(filename).name)[:120] or "upload.bin"
    target_dir = (settings.storage_dir / firm_id / client_id).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = (target_dir / f"{uuid.uuid4().hex[:12]}_{safe_base}").resolve()
    if not str(target_path).startswith(str(settings.storage_dir.resolve())):
        raise FileValidationError("Unsafe storage path detected.")
    target_path.write_bytes(content)
    return target_path


def resolve_firm_file(firm_id: str, storage_path: str) -> Path:
    """Resolve a stored file while guaranteeing it resides inside the firm's folder."""
    firm_root = (settings.storage_dir / firm_id).resolve()
    resolved = Path(storage_path).resolve()
    if not str(resolved).startswith(str(firm_root)) or not resolved.exists():
        raise FileNotFoundError("Document file not found in firm storage.")
    return resolved
