from typing import Protocol

from app.schemas import (
    AIReasoningResult,
    CommsGenerationResult,
    ExtractedDocumentData,
    GateFinding,
    VendorFormInput,
)


class AIConfigurationError(RuntimeError):
    """Raised when GEMINI_API_KEY is missing or invalid."""


class AIProvider(Protocol):
    async def extract_document(
        self,
        slot_name: str,
        filename: str,
        mime_type: str,
        content: bytes,
        declared_jurisdiction: str,
    ) -> ExtractedDocumentData:
        """Stage 2: Classify, score legibility, detect visual anomalies, and extract structured fields."""
        ...

    async def evaluate_reasoning(
        self,
        form: VendorFormInput,
        extracted_docs: list[ExtractedDocumentData],
        deterministic_findings: list[GateFinding],
    ) -> AIReasoningResult:
        """Stage 4: Evaluate legal entity name equivalence (Tiers 1-4) and cross-doc forensic consistency."""
        ...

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
        """Stage 6: Draft outbound vendor email and internal escalation alert (if Rejected)."""
        ...
