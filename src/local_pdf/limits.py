"""Limits on the input, checked before the expensive work. An environment variable raises or lowers each of them."""

import os
import re

from local_pdf.output import UserError, brief

MAX_FILE_MB = "LOCAL_PDF_MAX_FILE_MB"
MAX_DOCUMENT_PAGES = "LOCAL_PDF_MAX_DOCUMENT_PAGES"
MAX_MEGAPIXELS = "LOCAL_PDF_MAX_MEGAPIXELS"
DEFAULTS = {
    MAX_FILE_MB: 200,
    MAX_DOCUMENT_PAGES: 2_000,
    MAX_MEGAPIXELS: 40,  # A4 at 300 dpi has 8.7, an A0 poster at 150 dpi has 35
}


def limit(name: str) -> int:
    value = os.environ.get(name) or str(DEFAULTS[name])
    if not re.fullmatch(r"[1-9]\d{0,8}", value, re.ASCII):
        raise UserError(f"{name} must be a whole number above 0, not {brief(value)}")
    return int(value)
