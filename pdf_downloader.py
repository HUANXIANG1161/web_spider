"""Download PDF files with atomic writes."""

from __future__ import annotations

import hashlib
import logging
import re
from pathlib import Path
from urllib.parse import unquote, urlparse

import requests

from fetcher import HEADERS

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
PDF_DIR = BASE_DIR / "data" / "pdfs"
MAX_PDF_BYTES = 50 * 1024 * 1024
PDF_HEADERS = {**HEADERS, "Accept": "application/pdf,*/*"}


class PdfDownloadError(Exception):
    """Raised when the response is not a valid PDF."""


def pdf_filename(url: str) -> str:
    name = Path(unquote(urlparse(url).path)).name
    if name.lower().endswith(".pdf"):
        name = name[:-4]
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
    if not name:
        name = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]
    return f"{name}.pdf"


def download_pdf(
    url: str,
    dest_dir: str | Path = PDF_DIR,
    timeout: float = 30.0,
    max_bytes: int = MAX_PDF_BYTES,
) -> Path:
    """Download one PDF and return its local path.

    The file is written to ``*.part`` first, checked for the ``%PDF-``
    signature, then atomically moved into place.
    """
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / pdf_filename(url)
    tmp = dest.with_suffix(dest.suffix + ".part")

    try:
        with requests.get(
            url,
            headers=PDF_HEADERS,
            timeout=timeout,
            stream=True,
        ) as response:
            response.raise_for_status()
            content_type = response.headers.get("Content-Type", "").lower()
            if (
                "application/pdf" not in content_type
                and "application/octet-stream" not in content_type
            ):
                raise PdfDownloadError(
                    f"Content-Type 不是 PDF: {content_type!r}"
                )

            total = 0
            with open(tmp, "wb") as f:
                for chunk in response.iter_content(chunk_size=64 * 1024):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > max_bytes:
                        raise PdfDownloadError(
                            f"PDF 超过大小限制 {max_bytes} 字节"
                        )
                    f.write(chunk)

        with open(tmp, "rb") as f:
            if f.read(5) != b"%PDF-":
                raise PdfDownloadError("文件头不是 %PDF-")

        tmp.replace(dest)
        return dest

    except Exception:
        tmp.unlink(missing_ok=True)
        raise
