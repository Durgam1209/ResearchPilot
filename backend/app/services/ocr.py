import importlib.util
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any

import pymupdf

from app.core.config import Settings

_OCR_LOCK = threading.Lock()
_RAPIDOCR_INSTANCE: Any = None


def is_ocr_available(settings: Settings) -> tuple[bool, str]:
    """Check whether local OCR fallback is enabled and an engine is installed."""
    if not settings.ocr_enabled:
        return False, "disabled"
    if importlib.util.find_spec("rapidocr_onnxruntime") is not None:
        return True, "rapidocr-onnxruntime"
    if shutil.which("tesseract"):
        return True, "tesseract"
    return False, "unavailable"


def _get_rapidocr() -> Any:
    global _RAPIDOCR_INSTANCE
    with _OCR_LOCK:
        if _RAPIDOCR_INSTANCE is None:
            from rapidocr_onnxruntime import RapidOCR  # type: ignore[import-untyped]

            _RAPIDOCR_INSTANCE = RapidOCR()
        return _RAPIDOCR_INSTANCE


def ocr_pdf_page(
    page: pymupdf.Page,
    settings: Settings,
    *,
    ocr_engine: Any = None,
) -> tuple[str, str]:
    """Render a PDF page bitmap and extract OCR text using RapidOCR or Tesseract CLI."""
    if not settings.ocr_enabled and ocr_engine is None:
        return "", "disabled"

    pix = page.get_pixmap(dpi=settings.ocr_dpi)
    png_bytes = pix.tobytes("png")

    if ocr_engine is not None:
        raw_res, _ = ocr_engine(png_bytes)
        lines = [str(item[1]).strip() for item in (raw_res or []) if len(item) >= 2 and str(item[1]).strip()]
        return "\n".join(lines), getattr(ocr_engine, "engine_name", "custom-ocr")

    if importlib.util.find_spec("rapidocr_onnxruntime") is not None:
        engine = _get_rapidocr()
        raw_res, _ = engine(png_bytes)
        lines = [str(item[1]).strip() for item in (raw_res or []) if len(item) >= 2 and str(item[1]).strip()]
        return "\n".join(lines), "rapidocr-onnxruntime"

    tesseract_bin = shutil.which("tesseract")
    if tesseract_bin:
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            tmp_path = Path(tmp.name)
            tmp_path.write_bytes(png_bytes)
        try:
            proc = subprocess.run(
                [tesseract_bin, str(tmp_path), "stdout", "--psm", "6"],
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
            if proc.returncode == 0:
                return proc.stdout.strip(), "tesseract"
        finally:
            tmp_path.unlink(missing_ok=True)

    return "", "unavailable"
