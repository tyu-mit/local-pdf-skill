# Contributing

You need [uv](https://docs.astral.sh/uv/) and poppler (`sudo apt install poppler-utils`).

```sh
uv sync --all-extras
uv run ruff check
uv run ruff format --check
uv run pytest
```

- Write a failing test before a fix.
- Generate test PDFs in the tests (`tests/pdfs.py`). Do not add PDF files, and use no text or data from real documents.
- Every test has its own picture folder, see `tests/conftest.py`. No test may use the default folder, because it can hold pictures of an open chat.
- Never call the functions `process_pdf_with_ocr` and `process_pdf_with_ocr_bytes` of pdf-inspector. They can download models, and this program works offline.
- Print text of a document only after `without_invisible` and `without_markers` (`src/local_pdf/untrusted.py`). A new mark of the program must be added to `MARKER` there.
- Use absolute imports, and write code, comments and documents in English.
- Add a line to `CHANGELOG.md` for a change that users notice.
