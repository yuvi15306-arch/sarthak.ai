import base64
import json
from pathlib import Path

import httpx

from app.core.config import settings
from app.integrations.llm.provider import ExtractionOutput, ExtractionProvider
from app.schemas.invoice import ExtractedInvoiceSchema
from app.services.ocr_service import OCRResult


EXTRACTION_PROMPT = """You are an Indian Chartered Accountancy data extraction engine.
Extract structured invoice fields from the supplied document into strict JSON matching these keys:
invoice_number, invoice_date (YYYY-MM-DD), due_date (YYYY-MM-DD), supplier_name, supplier_gstin,
buyer_name, buyer_gstin, place_of_supply, currency, taxable_value, cgst_amount, sgst_amount,
igst_amount, cess_amount, total_amount, line_items (list of {description, hsn_sac, quantity, rate, taxable_amount, gst_rate_pct}),
confidence (0..1), field_confidences (map), source_references (map of field -> {page, line, snippet}).
Never invent missing numbers; use "0.00" or "" if absent and lower field_confidences accordingly."""


class GeminiExtractionProvider(ExtractionProvider):
    """Optional Google Gemini API provider behind the ExtractionProvider abstraction."""

    def extract(self, ocr: OCRResult, file_path: Path, mime_type: str) -> ExtractionOutput:
        if not settings.gemini_api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured.")

        parts: list[dict] = [{"text": EXTRACTION_PROMPT}]
        if ocr.full_text.strip():
            parts.append({"text": f"OCR TEXT:\n{ocr.full_text[:15000]}"})
        else:
            encoded = base64.b64encode(file_path.read_bytes()).decode("ascii")
            parts.append({"inline_data": {"mime_type": mime_type, "data": encoded}})

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.gemini_model}:generateContent"
        payload = {
            "contents": [{"parts": parts}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
        }
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(url, params={"key": settings.gemini_api_key}, json=payload)
            resp.raise_for_status()
            data = resp.json()

        raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
        parsed = json.loads(raw_text)
        schema = ExtractedInvoiceSchema.model_validate(parsed)
        return ExtractionOutput(
            schema=schema,
            provider_name="gemini-api",
            model_version=settings.gemini_model,
            prompt_version="gemini-invoice-v1",
        )
