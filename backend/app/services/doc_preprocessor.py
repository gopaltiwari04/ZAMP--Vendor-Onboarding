from dataclasses import dataclass
import hashlib
import io
from pathlib import Path
from PIL import Image, ImageOps
from pypdf import PdfReader, PdfWriter

from app.config import settings


MAX_IMAGE_EDGE_PX = 2400
MAX_PDF_PAGES = 8


class FileValidationError(ValueError):
    """Raised when uploaded file violates size, MIME, or magic-byte rules."""


@dataclass
class PreprocessedDocument:
    content: bytes
    mime_type: str
    sha256_hash: str
    notes: str = ""
    password_protected: bool = False


def detect_mime_from_magic(content: bytes, filename: str, declared_mime: str | None = None) -> str:
    """Validate file magic bytes against PDF, PNG, JPEG, and WebP."""
    if not content:
        raise FileValidationError(f"Uploaded file '{filename}' is empty (0 bytes).")

    max_bytes = settings.max_file_size_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise FileValidationError(
            f"File '{filename}' exceeds maximum size of {settings.max_file_size_mb} MB."
        )

    if content.startswith(b"%PDF"):
        return "application/pdf"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"

    ext = Path(filename).suffix.lower()
    raise FileValidationError(
        f"File '{filename}' (declared '{declared_mime}', ext '{ext}') failed magic-byte verification. "
        "Only valid PDF, PNG, JPEG, and WebP files are accepted."
    )


def preprocess_uploaded_document(
    content: bytes,
    filename: str,
    declared_mime: str | None = None,
) -> PreprocessedDocument:
    """
    Validate magic bytes, orient/normalize/resize large camera images, and inspect PDFs
    for encryption or excessive page counts before AI extraction.
    """
    detected_mime = detect_mime_from_magic(content, filename, declared_mime)
    raw_hash = hashlib.sha256(content).hexdigest()

    if detected_mime == "application/pdf":
        try:
            reader = PdfReader(io.BytesIO(content))
        except Exception as exc:
            raise FileValidationError(f"Uploaded PDF '{filename}' is corrupted or unreadable: {exc}") from exc

        if reader.is_encrypted:
            try:
                decrypted = reader.decrypt("")
            except Exception:
                decrypted = 0
            if not decrypted:
                return PreprocessedDocument(
                    content=content,
                    mime_type=detected_mime,
                    sha256_hash=raw_hash,
                    notes="PDF is password-protected / encrypted.",
                    password_protected=True,
                )

        total_pages = len(reader.pages)
        if total_pages == 0:
            raise FileValidationError(f"Uploaded PDF '{filename}' has 0 pages.")

        if total_pages > MAX_PDF_PAGES:
            writer = PdfWriter()
            for idx in range(MAX_PDF_PAGES):
                writer.add_page(reader.pages[idx])
            out_buf = io.BytesIO()
            writer.write(out_buf)
            trimmed = out_buf.getvalue()
            return PreprocessedDocument(
                content=trimmed,
                mime_type=detected_mime,
                sha256_hash=raw_hash,
                notes=f"PDF has {total_pages} pages; analyzed first {MAX_PDF_PAGES} pages.",
                password_protected=False,
            )

        return PreprocessedDocument(
            content=content,
            mime_type=detected_mime,
            sha256_hash=raw_hash,
            notes="",
            password_protected=False,
        )

    # Image preprocessing: EXIF transpose, normalize RGBA/CMYK -> RGB, downscale > 2400px
    try:
        with Image.open(io.BytesIO(content)) as opened:
            img = ImageOps.exif_transpose(opened)
            notes: list[str] = []

            if img.mode in {"RGBA", "LA"} or (img.mode == "P" and "transparency" in img.info):
                rgba = img.convert("RGBA")
                bg = Image.new("RGB", rgba.size, (255, 255, 255))
                bg.paste(rgba, mask=rgba.split()[3])
                img = bg
            elif img.mode != "RGB":
                img = img.convert("RGB")

            max_dim = max(img.size)
            if max_dim > MAX_IMAGE_EDGE_PX:
                ratio = MAX_IMAGE_EDGE_PX / float(max_dim)
                new_size = (max(1, int(img.width * ratio)), max(1, int(img.height * ratio)))
                img = img.resize(new_size, Image.Resampling.LANCZOS)
                notes.append(f"Downscaled from max {max_dim}px to {MAX_IMAGE_EDGE_PX}px for OCR.")

            out_buf = io.BytesIO()
            out_mime = "image/jpeg" if detected_mime == "image/jpeg" else "image/png"
            if out_mime == "image/jpeg":
                img.save(out_buf, format="JPEG", quality=90, optimize=True)
            else:
                img.save(out_buf, format="PNG", optimize=True)
            processed_bytes = out_buf.getvalue()
            return PreprocessedDocument(
                content=processed_bytes,
                mime_type=out_mime,
                sha256_hash=raw_hash,
                notes=" ".join(notes),
                password_protected=False,
            )
    except FileValidationError:
        raise
    except Exception as exc:
        raise FileValidationError(f"Uploaded image '{filename}' is invalid or corrupted: {exc}") from exc
