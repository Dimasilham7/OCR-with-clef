from __future__ import annotations

import base64
import io
import logging
import re

from PIL import Image, ImageEnhance, ImageOps

from app.clients.cloudflare import CloudflareAIClient, CloudflareAIError
from app.config import Settings
from app.schemas import DocumentTypeResult, OcrPage, OcrResult
from app.services.fields import FieldExtractionService

logger = logging.getLogger(__name__)

TEXT_LAYER_MIME = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.ms-excel",
    "text/html",
    "application/xhtml+xml",
    "text/csv",
    "application/xml",
    "text/xml",
    "application/vnd.oasis.opendocument.text",
    "application/vnd.oasis.opendocument.spreadsheet",
}

IMAGE_MIME = {
    "image/jpeg",
    "image/jpg",
    "image/png",
    "image/webp",
    "image/gif",
    "image/bmp",
}

EXT_MIME = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".doc": "application/msword",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".xls": "application/vnd.ms-excel",
    ".html": "text/html",
    ".htm": "text/html",
    ".csv": "text/csv",
    ".xml": "application/xml",
    ".odt": "application/vnd.oasis.opendocument.text",
    ".ods": "application/vnd.oasis.opendocument.spreadsheet",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
}

MIN_TEXT_CHARS = 40
MAX_CLAIRIC_MEDIA = 4


def detect_mime(filename: str, content_type: str | None) -> str:
    if content_type and content_type != "application/octet-stream":
        return content_type.split(";")[0].strip().lower()
    lower = filename.lower()
    for ext, mime in EXT_MIME.items():
        if lower.endswith(ext):
            return mime
    return "application/octet-stream"


def preprocess_image(image_bytes: bytes) -> tuple[bytes, str]:
    """Improve scan readability; return JPEG bytes + content type for Clairic/Clef."""
    with Image.open(io.BytesIO(image_bytes)) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode not in ("L", "RGB"):
            img = img.convert("RGB")

        gray = ImageOps.grayscale(img)
        gray = ImageOps.autocontrast(gray)
        gray = ImageEnhance.Sharpness(gray).enhance(1.3)

        width, height = gray.size
        short_side = min(width, height)
        if short_side < 1000:
            scale = 1000 / short_side
            gray = gray.resize(
                (int(width * scale), int(height * scale)),
                Image.Resampling.LANCZOS,
            )

        width, height = gray.size
        pixels = width * height
        # Clairic does not downscale large images for tokenization — keep ~2MP for cost/size
        max_pixels = 2_000_000
        if pixels > max_pixels:
            scale = (max_pixels / pixels) ** 0.5
            gray = gray.resize(
                (max(1, int(width * scale)), max(1, int(height * scale))),
                Image.Resampling.LANCZOS,
            )

        rgb = gray.convert("RGB")
        out = io.BytesIO()
        rgb.save(out, format="JPEG", quality=88, optimize=True)
        data = out.getvalue()
        # Clairic limit 4 MiB per image
        if len(data) > 3_500_000:
            out = io.BytesIO()
            rgb.save(out, format="JPEG", quality=70, optimize=True)
            data = out.getvalue()
        return data, "image/jpeg"


def to_b64_obj(data: bytes, content_type: str) -> dict[str, str]:
    return {
        "content_type": content_type,
        "base64": base64.b64encode(data).decode("ascii"),
    }


def cleanup_markdown(text: str) -> str:
    if not text:
        return ""
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    return text.strip()


def page_quality(markdown: str, page: int = 1) -> OcrPage:
    text = markdown or ""
    char_count = len(text)
    low_quality = char_count < MIN_TEXT_CHARS
    return OcrPage(
        page=page,
        markdown=text,
        char_count=char_count,
        unreadable_count=0,
        low_quality=low_quality,
    )


def render_pdf_pages(pdf_bytes: bytes, max_pages: int, dpi: int = 180) -> list[bytes]:
    import fitz  # PyMuPDF

    images: list[bytes] = []
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        page_count = min(len(doc), max_pages)
        zoom = dpi / 72.0
        matrix = fitz.Matrix(zoom, zoom)
        for i in range(page_count):
            page = doc.load_page(i)
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            images.append(pix.tobytes("png"))
    return images


def pdf_page_count(pdf_bytes: bytes) -> int:
    import fitz

    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        return len(doc)


class OcrService:
    """
    Read path: Clairic (System One extraction).

    - Images -> Clairic `images`
    - PDF (<=4 pages, <=4MiB) -> Clairic `documents`
    - Larger/scanned PDF -> render first N pages to images -> Clairic
    - Office/HTML/CSV -> toMarkdown text state -> Clairic fields
    """

    def __init__(self, client: CloudflareAIClient, settings: Settings) -> None:
        self.client = client
        self.settings = settings
        self.fields = FieldExtractionService(client)

    async def extract(
        self,
        *,
        filename: str,
        content: bytes,
        content_type: str | None = None,
        document_type_hint: str | None = None,
        extract_fields: bool = True,
    ) -> tuple[OcrResult, list[tuple[bytes, str]]]:
        mime = detect_mime(filename, content_type)
        warnings: list[str] = []
        clef_images: list[tuple[bytes, str]] = []

        if not extract_fields:
            # Still need Clairic for readable extraction — fields are the read model
            warnings.append("extract_fields=false ignored for Clairic read path")

        try:
            if mime in IMAGE_MIME or content[:8].startswith(b"\x89PNG") or content[:3] == b"\xff\xd8\xff":
                return await self._read_image(content, document_type_hint)

            if mime == "application/pdf" or filename.lower().endswith(".pdf"):
                return await self._read_pdf(content, document_type_hint)

            # Office / HTML / CSV: free toMarkdown -> Clairic on text state
            if mime in TEXT_LAYER_MIME or filename.lower().endswith(
                (".docx", ".doc", ".xlsx", ".xls", ".html", ".htm", ".csv", ".odt", ".ods", ".xml")
            ):
                return await self._read_via_tomarkdown(
                    filename=filename,
                    content=content,
                    mime=mime,
                    document_type_hint=document_type_hint,
                )

            # Fallback: try toMarkdown then Clairic
            return await self._read_via_tomarkdown(
                filename=filename,
                content=content,
                mime=mime,
                document_type_hint=document_type_hint,
            )
        except CloudflareAIError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.exception("Read/extract failed")
            raise CloudflareAIError(f"Failed to read document: {exc}") from exc

    async def _read_image(
        self,
        image_bytes: bytes,
        document_type_hint: str | None,
    ) -> tuple[OcrResult, list[tuple[bytes, str]]]:
        processed, ctype = preprocess_image(image_bytes)
        images = [to_b64_obj(processed, ctype)]
        extracted = await self.fields.extract_from_media(
            state="Read the attached HR document image and extract the requested fields.",
            images=images,
            document_type_hint=document_type_hint,
        )
        return self._to_ocr_result(extracted, method="clairic", media_images=[(processed, ctype)])

    async def _read_pdf(
        self,
        pdf_bytes: bytes,
        document_type_hint: str | None,
    ) -> tuple[OcrResult, list[tuple[bytes, str]]]:
        warnings: list[str] = []
        pages = pdf_page_count(pdf_bytes)
        max_pages = min(self.settings.max_pdf_pages, MAX_CLAIRIC_MEDIA)

        # Prefer native Clairic PDF documents when small enough
        if pages <= max_pages and len(pdf_bytes) <= 4_000_000:
            documents = [to_b64_obj(pdf_bytes, "application/pdf")]
            extracted = await self.fields.extract_from_media(
                state="Read the attached HR PDF and extract the requested fields.",
                documents=documents,
                document_type_hint=document_type_hint,
            )
            # Also prepare page images for Clef vision (optional, first pages)
            clef_images: list[tuple[bytes, str]] = []
            try:
                rendered = render_pdf_pages(pdf_bytes, max_pages=min(pages, 4))
                for png in rendered[:4]:
                    processed, ctype = preprocess_image(png)
                    clef_images.append((processed, ctype))
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"Could not rasterize PDF for Clef images: {exc}")

            result, images = self._to_ocr_result(
                extracted, method="clairic", media_images=clef_images
            )
            result.warnings = warnings + result.warnings
            if pages > max_pages:
                result.warnings.append(
                    f"PDF has {pages} pages; Clairic processed up to {max_pages}"
                )
            return result, images

        # Large / many-page PDF: rasterize first N pages into Clairic images
        warnings.append(
            f"PDF has {pages} pages or is large — rendering first {max_pages} pages for Clairic"
        )
        rendered = render_pdf_pages(pdf_bytes, max_pages=max_pages)
        images_b64: list[dict[str, str]] = []
        clef_images = []
        for png in rendered:
            processed, ctype = preprocess_image(png)
            images_b64.append(to_b64_obj(processed, ctype))
            clef_images.append((processed, ctype))

        extracted = await self.fields.extract_from_media(
            state="Read the attached scanned HR PDF pages and extract the requested fields.",
            images=images_b64,
            document_type_hint=document_type_hint,
        )
        result, images = self._to_ocr_result(
            extracted, method="clairic", media_images=clef_images
        )
        result.warnings = warnings + result.warnings
        return result, images

    async def _read_via_tomarkdown(
        self,
        *,
        filename: str,
        content: bytes,
        mime: str,
        document_type_hint: str | None,
    ) -> tuple[OcrResult, list[tuple[bytes, str]]]:
        warnings: list[str] = []
        try:
            md_result = await self.client.to_markdown(
                filename=filename,
                content=content,
                content_type=mime,
            )
        except CloudflareAIError as exc:
            warnings.append(f"toMarkdown failed: {exc}")
            md_result = {"format": "error", "data": "", "error": str(exc)}

        text = ""
        if md_result.get("format") != "error":
            text = cleanup_markdown(str(md_result.get("data") or ""))
        else:
            warnings.append(str(md_result.get("error") or "toMarkdown error"))

        if len(text) < MIN_TEXT_CHARS:
            # If it's somehow a PDF mis-routed, try PDF path
            if mime == "application/pdf" or filename.lower().endswith(".pdf"):
                return await self._read_pdf(content, document_type_hint)
            raise CloudflareAIError(
                "Document text layer empty/thin and no Clairic media path available"
            )

        extracted = await self.fields.extract_from_media(
            state=text,
            document_type_hint=document_type_hint,
        )
        result, images = self._to_ocr_result(
            extracted, method="clairic", media_images=[], source_text=text
        )
        result.warnings = warnings + result.warnings
        return result, images

    def _to_ocr_result(
        self,
        extracted: dict,
        *,
        method: str,
        media_images: list[tuple[bytes, str]],
        source_text: str | None = None,
    ) -> tuple[OcrResult, list[tuple[bytes, str]]]:
        readable = extracted.get("readable_text") or ""
        values = extracted.get("values") or {}
        # Prefer Clairic-composed readable text; fall back to source text layer
        full_text = readable.strip() or (source_text or "").strip()

        fields_out = dict(values)
        fields_out["_confidence"] = extracted.get("confidence")
        if extracted.get("usage"):
            fields_out["_usage"] = extracted.get("usage")

        page = page_quality(full_text, page=1)
        warnings: list[str] = []
        if page.low_quality:
            warnings.append(
                "Extracted content looks thin — re-scan at higher resolution or check document type hint"
            )

        doc_type = extracted.get("document_type") or values.get("document_type") or "other"
        return (
            OcrResult(
                method=method,
                pages=[page],
                full_text=full_text,
                fields=fields_out,
                document_type=DocumentTypeResult(value=str(doc_type)),
                warnings=warnings,
            ),
            media_images,
        )
