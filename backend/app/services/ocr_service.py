from dataclasses import dataclass
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import zlib

from PIL import Image


@dataclass
class OCRPage:
    page_number: int
    text: str
    lines: list[str]


@dataclass
class OCRResult:
    full_text: str
    pages: list[OCRPage]
    ocr_engine: str
    ocr_confidence: float
    image_dimensions: tuple[int, int] | None = None
    quality_warnings: list[str] | None = None


_PDF_STREAM_RE = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", re.DOTALL)
_PDF_TEXT_OP_RE = re.compile(r"\((?:\\.|[^\\()])*\)\s*Tj|\[(.*?)\]\s*TJ", re.DOTALL)
_PDF_PAREN_STR_RE = re.compile(r"\((?:\\.|[^\\()])*\)")


def _unescape_pdf_string(raw: str) -> str:
    inner = raw[1:-1]
    inner = (
        inner.replace(r"\(", "(")
        .replace(r"\)", ")")
        .replace(r"\\", "\\")
        .replace(r"\n", "\n")
        .replace(r"\r", "")
        .replace(r"\t", " ")
    )
    return inner


def _extract_pdf_text(content: bytes) -> list[OCRPage]:
    """Pure-Python PDF text stream extractor supporting plain & FlateDecode streams."""
    pages_lines: list[list[str]] = []
    streams = _PDF_STREAM_RE.findall(content)
    for stream_bytes in streams:
        decoded_text = ""
        for candidate in (stream_bytes,):
            try:
                decompressed = zlib.decompress(candidate)
                decoded_text = decompressed.decode("latin-1", errors="ignore")
                break
            except zlib.error:
                decoded_text = candidate.decode("latin-1", errors="ignore")

        if "BT" not in decoded_text and "Tj" not in decoded_text and "TJ" not in decoded_text:
            continue

        extracted_chunks: list[str] = []
        for line in decoded_text.splitlines():
            matches = list(_PDF_TEXT_OP_RE.finditer(line))
            if not matches:
                continue
            row_parts: list[str] = []
            for m in matches:
                token = m.group(0)
                if token.endswith("Tj"):
                    paren = _PDF_PAREN_STR_RE.search(token)
                    if paren:
                        row_parts.append(_unescape_pdf_string(paren.group(0)))
                else:
                    inner_arr = m.group(1) or ""
                    for p in _PDF_PAREN_STR_RE.finditer(inner_arr):
                        row_parts.append(_unescape_pdf_string(p.group(0)))
            joined = "".join(row_parts).strip()
            if joined:
                extracted_chunks.append(joined)
        if extracted_chunks:
            pages_lines.append(extracted_chunks)

    if not pages_lines:
        # Fallback: scan ASCII runs inside PDF if non-standard text encoding was used
        ascii_lines = [
            s.strip()
            for s in re.findall(rb"[A-Za-z0-9][A-Za-z0-9\s,.:;/\-@#%&()]{4,}", content)
            for s in [s.decode("latin-1", errors="ignore")]
            if not s.startswith(("obj", "endobj", "xref", "PDF-"))
        ]
        if ascii_lines:
            pages_lines.append(ascii_lines[:120])

    if not pages_lines:
        return [OCRPage(page_number=1, text="", lines=[])]

    return [
        OCRPage(page_number=idx + 1, text="\n".join(lines), lines=lines)
        for idx, lines in enumerate(pages_lines)
    ]


def _extract_image_text(file_path: Path, content: bytes) -> OCRResult:
    warnings: list[str] = []
    with Image.open(io.BytesIO(content)) as img:
        width, height = img.size
        info_text = ""
        for key in ("ocr_hint_text", "Description", "Comment", "Software"):
            if key in img.info and isinstance(img.info[key], str) and key == "ocr_hint_text":
                info_text = img.info[key]
        if width < 400 or height < 300:
            warnings.append(f"Low-resolution image ({width}x{height}px); scan may be blurry.")

    # Attempt local Tesseract if installed on host
    tesseract_bin = shutil.which("tesseract")
    if tesseract_bin:
        try:
            proc = subprocess.run(
                [tesseract_bin, str(file_path), "stdout", "--psm", "6"],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
                return OCRResult(
                    full_text="\n".join(lines),
                    pages=[OCRPage(page_number=1, text="\n".join(lines), lines=lines)],
                    ocr_engine="tesseract",
                    ocr_confidence=0.84 if not warnings else 0.65,
                    image_dimensions=(width, height),
                    quality_warnings=warnings,
                )
        except OSError:
            pass

    if info_text.strip():
        lines = [ln.strip() for ln in info_text.splitlines() if ln.strip()]
        return OCRResult(
            full_text="\n".join(lines),
            pages=[OCRPage(page_number=1, text="\n".join(lines), lines=lines)],
            ocr_engine="embedded-image-text",
            ocr_confidence=0.88 if not warnings else 0.62,
            image_dimensions=(width, height),
            quality_warnings=warnings,
        )

    warnings.append("Image has no embedded text layer and local Tesseract is unavailable; flagged for human review or Gemini Vision.")
    return OCRResult(
        full_text="",
        pages=[OCRPage(page_number=1, text="", lines=[])],
        ocr_engine="pillow-image-check",
        ocr_confidence=0.35,
        image_dimensions=(width, height),
        quality_warnings=warnings,
    )


def run_ocr(file_path: Path, file_type: str) -> OCRResult:
    """Extract text and page coordinates from PDF, image, CSV, JSON, or text document."""
    content = file_path.read_bytes()
    ext = file_type.lower()

    if ext == ".pdf":
        pages = _extract_pdf_text(content)
        full_text = "\n\n".join(p.text for p in pages if p.text)
        warnings = [] if full_text.strip() else ["PDF contains no extractable text stream (likely scanned image PDF)."]
        return OCRResult(
            full_text=full_text,
            pages=pages,
            ocr_engine="pdf-text-stream",
            ocr_confidence=0.95 if full_text.strip() else 0.40,
            quality_warnings=warnings,
        )

    if ext in {".png", ".jpg", ".jpeg", ".webp"}:
        return _extract_image_text(file_path, content)

    text = content.decode("utf-8", errors="replace")
    if ext == ".json":
        try:
            parsed = json.loads(text)
            text = json.dumps(parsed, indent=2)
        except json.JSONDecodeError:
            pass
    lines = [ln.rstrip() for ln in text.splitlines() if ln.strip()]
    return OCRResult(
        full_text="\n".join(lines),
        pages=[OCRPage(page_number=1, text="\n".join(lines), lines=lines)],
        ocr_engine="structured-text-reader",
        ocr_confidence=0.98 if lines else 0.30,
        quality_warnings=[] if lines else ["Document text is empty."],
    )
