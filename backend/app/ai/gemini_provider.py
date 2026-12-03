import asyncio
import json
import time
from google import genai
from google.genai import types

from app.ai.base import AIConfigurationError
from app.ai.prompts import COMMS_SYSTEM_PROMPT, EXTRACTION_SYSTEM_PROMPT, REASONING_SYSTEM_PROMPT
from app.config import settings
from app.schemas import (
    AIReasoningResult,
    BatchDocumentExtractionResult,
    CommsGenerationResult,
    ExtractedDocumentData,
    GateFinding,
    VendorFormInput,
)


# Process-wide cooldown map so exhausted daily-quota models are skipped cleanly across calls.
_MODEL_COOLDOWN_UNTIL: dict[str, float] = {}
_DAILY_COOLDOWN_SECONDS = 900.0


def clear_model_cooldowns() -> None:
    _MODEL_COOLDOWN_UNTIL.clear()


def _is_quota_or_transient_error(exc: Exception) -> tuple[bool, bool]:
    """
    Returns (is_fallback_eligible, skip_retry_cooldown_immediately).
    429 / RESOURCE_EXHAUSTED / 503 / 404 (unavailable model) trigger fallback.
    Daily 429 and 404 skip retries and cool down immediately so subsequent stages don't stall.
    """
    msg = str(exc)
    upper = msg.upper()
    is_daily_or_missing = (
        "GENERATEREQUESTSPERDAY" in upper
        or "PERDAY" in upper
        or "404" in msg
        or "NOT_FOUND" in upper
    )
    is_quota_or_unavailable = (
        "429" in msg
        or "RESOURCE_EXHAUSTED" in upper
        or "503" in msg
        or "UNAVAILABLE" in upper
        or "OVERLOADED" in upper
        or "404" in msg
        or "NOT_FOUND" in upper
    )
    return is_quota_or_unavailable, is_daily_or_missing


class GeminiAIProvider:
    """Live Google Gemini API implementation (Stages 2, 4, 6) with configurable model fallback."""

    def __init__(
        self,
        api_key: str | None = None,
        model_name: str | None = None,
        fallback_models: list[str] | None = None,
    ):
        self.api_key = (api_key or settings.gemini_api_key or "").strip()
        primary = (model_name or settings.gemini_model).strip()
        fallbacks = (
            fallback_models
            if fallback_models is not None
            else settings.gemini_fallback_model_list
        )
        seen: set[str] = set()
        self.model_chain: list[str] = []
        for m in [primary, *fallbacks]:
            m_clean = m.strip()
            if m_clean and m_clean not in seen:
                seen.add(m_clean)
                self.model_chain.append(m_clean)
        self.model_name = self.model_chain[0]
        self.last_model_used: str | None = None
        self.fallback_history: list[dict[str, str]] = []
        self._client: genai.Client | None = None

    def _get_client(self) -> genai.Client:
        if not self.api_key or self.api_key == "your_gemini_api_key_here":
            raise AIConfigurationError(
                "GEMINI_API_KEY is not configured. Set a valid Gemini API key in backend/.env to run live multimodal extraction and reasoning."
            )
        if self._client is None:
            self._client = genai.Client(
                api_key=self.api_key,
                http_options=types.HttpOptions(api_version="v1beta"),
            )
        return self._client

    def _active_candidates(self) -> list[str]:
        now = time.monotonic()
        ready = [m for m in self.model_chain if _MODEL_COOLDOWN_UNTIL.get(m, 0.0) <= now]
        # If every model cooled down, still allow trying the chain rather than deadlocking
        return ready if ready else list(self.model_chain)

    async def _generate_structured(self, contents: list, system_instruction: str, schema_cls):
        client = self._get_client()
        candidates = self._active_candidates()
        last_err: Exception | None = None

        for idx, model_id in enumerate(candidates):
            def _call_sync(active_model: str = model_id):
                return client.models.generate_content(
                    model=active_model,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        response_mime_type="application/json",
                        response_schema=schema_cls,
                        temperature=0.1,
                    ),
                )

            for attempt in range(2):
                try:
                    response = await asyncio.to_thread(_call_sync)
                    self.last_model_used = model_id
                    if getattr(response, "parsed", None) is not None:
                        return response.parsed
                    raw_text = (response.text or "").strip()
                    return schema_cls.model_validate_json(raw_text)
                except AIConfigurationError:
                    raise
                except Exception as exc:
                    last_err = exc
                    eligible, is_daily = _is_quota_or_transient_error(exc)
                    if not eligible:
                        raise RuntimeError(
                            f"Gemini structured generation failed on '{model_id}': {exc}"
                        ) from exc
                    if is_daily:
                        _MODEL_COOLDOWN_UNTIL[model_id] = time.monotonic() + _DAILY_COOLDOWN_SECONDS
                        if idx + 1 < len(candidates):
                            self.fallback_history.append(
                                {
                                    "from_model": model_id,
                                    "to_model": candidates[idx + 1],
                                    "reason": "daily_quota_exhausted",
                                }
                            )
                        break  # immediately fall back to next model
                    if attempt == 0:
                        await asyncio.sleep(1.5)
                    elif idx + 1 < len(candidates):
                        self.fallback_history.append(
                            {
                                "from_model": model_id,
                                "to_model": candidates[idx + 1],
                                "reason": "transient_rate_or_server_error",
                            }
                        )

        raise RuntimeError(
            f"Gemini structured generation exhausted all models {candidates}: {last_err}"
        )

    async def extract_document(
        self,
        slot_name: str,
        filename: str,
        mime_type: str,
        content: bytes,
        declared_jurisdiction: str,
    ) -> ExtractedDocumentData:
        prompt = (
            f"Upload slot: {slot_name}\n"
            f"Filename: {filename}\n"
            f"Declared vendor jurisdiction: {declared_jurisdiction}\n"
            "Extract all visible fields accurately into JSON and set `slot_name` to the provided upload slot."
        )
        part = types.Part.from_bytes(data=content, mime_type=mime_type)
        result: ExtractedDocumentData = await self._generate_structured(
            contents=[part, prompt],
            system_instruction=EXTRACTION_SYSTEM_PROMPT,
            schema_cls=ExtractedDocumentData,
        )
        result.slot_name = slot_name
        return result

    async def extract_documents_batch(
        self,
        docs_input: list[dict],
        declared_jurisdiction: str,
    ) -> list[ExtractedDocumentData]:
        """Extract all uploaded documents in a single multimodal Gemini call to save latency & RPD quota."""
        contents: list = [
            f"Declared vendor jurisdiction: {declared_jurisdiction}\n"
            f"Analyze the following {len(docs_input)} vendor documents and return one ExtractedDocumentData object per document in `documents`, preserving exact `slot_name` values."
        ]
        for idx, item in enumerate(docs_input, start=1):
            contents.append(
                f"--- Document {idx}: slot_name='{item['slot_name']}', filename='{item['filename']}' ---"
            )
            contents.append(types.Part.from_bytes(data=item["content"], mime_type=item["mime_type"]))

        batch: BatchDocumentExtractionResult = await self._generate_structured(
            contents=contents,
            system_instruction=EXTRACTION_SYSTEM_PROMPT,
            schema_cls=BatchDocumentExtractionResult,
        )
        by_slot = {d.slot_name: d for d in batch.documents}
        ordered: list[ExtractedDocumentData] = []
        for idx, item in enumerate(docs_input):
            slot = item["slot_name"]
            ext = by_slot.get(slot) or (batch.documents[idx] if idx < len(batch.documents) else None)
            if ext is None:
                raise RuntimeError(f"Gemini batch extraction omitted document for slot '{slot}'.")
            ext.slot_name = slot
            ordered.append(ext)
        return ordered

    async def evaluate_reasoning(
        self,
        form: VendorFormInput,
        extracted_docs: list[ExtractedDocumentData],
        deterministic_findings: list[GateFinding],
    ) -> AIReasoningResult:
        payload = {
            "submitted_form": form.model_dump(mode="json"),
            "extracted_documents": [d.model_dump(mode="json") for d in extracted_docs],
            "deterministic_gate_findings": [f.model_dump(mode="json") for f in deterministic_findings],
        }
        prompt = (
            "Evaluate entity name equivalence, address coherence, and any subtle cross-document forensic issues.\n"
            f"Context JSON:\n{json.dumps(payload, indent=2)}"
        )
        return await self._generate_structured(
            contents=[prompt],
            system_instruction=REASONING_SYSTEM_PROMPT,
            schema_cls=AIReasoningResult,
        )

    async def draft_communications(
        self,
        case_id: str,
        version_number: int,
        resubmission_count: int,
        max_resubmissions: int,
        final_decision: str,
        vendor_code: str | None,
        form: VendorFormInput,
        all_findings: list[GateFinding],
        ai_reasoning: AIReasoningResult,
    ) -> CommsGenerationResult:
        payload = {
            "case_id": case_id,
            "version_number": version_number,
            "resubmission_count": resubmission_count,
            "max_resubmissions": max_resubmissions,
            "final_decision": final_decision,
            "vendor_code": vendor_code,
            "vendor_contact": {
                "contact_name": form.contact_name,
                "contact_email": form.contact_email,
                "legal_name": form.legal_name,
                "jurisdiction": form.jurisdiction,
            },
            "all_findings": [f.model_dump(mode="json") for f in all_findings],
            "ai_summary": ai_reasoning.reasoning_summary,
        }
        prompt = (
            "Draft the vendor outbound email and (if Rejected) internal risk escalation alert.\n"
            f"Run Summary JSON:\n{json.dumps(payload, indent=2)}"
        )
        result: CommsGenerationResult = await self._generate_structured(
            contents=[prompt],
            system_instruction=COMMS_SYSTEM_PROMPT,
            schema_cls=CommsGenerationResult,
        )
        if not result.vendor_email.to_email:
            result.vendor_email.to_email = form.contact_email
        return result
