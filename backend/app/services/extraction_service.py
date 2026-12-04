from pathlib import Path

from app.core.config import settings
from app.integrations.llm.gemini_provider import GeminiExtractionProvider
from app.integrations.llm.indian_invoice_parser import DeterministicIndianInvoiceProvider
from app.integrations.llm.provider import ExtractionOutput
from app.services.ocr_service import OCRResult


def extract_invoice_structured(ocr: OCRResult, file_path: Path, mime_type: str) -> ExtractionOutput:
    """Run Gemini extraction when configured, otherwise use deterministic Indian invoice extraction."""
    if settings.gemini_api_key:
        try:
            return GeminiExtractionProvider().extract(ocr, file_path, mime_type)
        except Exception:
            # Deterministic fallback keeps pipeline reliable if external LLM fails or times out
            pass
    return DeterministicIndianInvoiceProvider().extract(ocr, file_path, mime_type)
