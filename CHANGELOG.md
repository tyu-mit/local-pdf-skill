# Changelog

## 0.1.0 - unreleased

First public version.

- Command line tool `local-pdf` with `inspect`, `search`, `read`, `render` and `clean`.
- Agent skill in `skills/local-pdf`.
- Local MCP server `local-pdf-mcp` over stdio, whose `render` returns pictures.
- A bulk cleanup over MCP needs `all_old_runs` with the JSON value `true`; the text `"true"` and the number 1 are refused.
- The optional MCP SDK is limited to 2.4.x, because the server uses an internal part of it to refuse unknown arguments.
- Pictures go to RAM where the system has a per-user tmpfs. Elsewhere `LOCAL_PDF_PAGES_DIR` is required.
- Limits on file size, page count, rendered pixels and output.
