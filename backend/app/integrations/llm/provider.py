from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from app.schemas.invoice import ExtractedInvoiceSchema
from app.services.ocr_service import OCRResult


@dataclass
class ExtractionOutput:
    schema: ExtractedInvoiceSchema
    provider_name: str
    model_version: str
    prompt_version: str


class ExtractionProvider(ABC):
    """Abstraction over deterministic parsers and LLM extraction providers (e.g., Gemini)."""

    @abstractmethod
    def extract(self, ocr: OCRResult, file_path: Path, mime_type: str) -> ExtractionOutput:
        """Convert OCR / document content into a strict ExtractedInvoiceSchema."""
