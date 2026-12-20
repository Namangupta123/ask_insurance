"""OCR image bytes on the app server; no image is sent to Groq."""

from __future__ import annotations

import subprocess
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError


MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_IMAGE_PIXELS = 25_000_000


def ocr_image(data: bytes, language: str = "eng") -> str:
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError("Image exceeds the 20 MB limit")
    try:
        with Image.open(BytesIO(data)) as original:
            if original.width * original.height > MAX_IMAGE_PIXELS:
                raise ValueError("Image exceeds the 25 megapixel limit")
            image = ImageOps.exif_transpose(original).convert("RGB")
            if image.width < 1600:
                scale = min(2.5, 1600 / image.width)
                image = image.resize(
                    (round(image.width * scale), round(image.height * scale)),
                    Image.Resampling.LANCZOS,
                )
            cleaned = BytesIO()
            image.save(cleaned, format="PNG")  # Removes EXIF metadata before OCR.
    except UnidentifiedImageError as exc:
        raise ValueError("Image format could not be read") from exc

    try:
        result = subprocess.run(
            ["tesseract", "stdin", "stdout", "-l", language],
            input=cleaned.getvalue(),
            capture_output=True,
            timeout=45,
            check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("Tesseract is not installed on the app server") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("OCR timed out for this image") from exc
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"OCR failed: {detail or 'unknown Tesseract error'}")
    return result.stdout.decode("utf-8", errors="replace").strip()
