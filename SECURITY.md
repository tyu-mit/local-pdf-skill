# Security

## Report a problem

Please use GitHub private vulnerability reporting: open the "Security" tab of this repository and choose "Report a vulnerability". Do not open a public issue for a security problem.

Only the latest version gets fixes.

## What the program protects

- Poppler programs are started without a shell, with a time limit, and their files are removed if they fail.
- Pictures are in a folder with mode 0700. Symlinks and folders of other users are refused.
- `clean` deletes only folders whose name is a run ID: the one with the given ID, or in bulk mode all that are older than 60 minutes. On the command line, bulk mode is `clean` without a run ID. Over MCP it must be asked for with `all_old_runs: true`. An empty or malformed ID, and an unknown argument of an MCP tool, are errors.
- File size, page count and rendered pixels are limited.
- Control characters, except tabs and line breaks, and invisible format characters are removed from the title and text of a document, from file names in messages, and from all error messages of `local-pdf`. Among them are terminal codes (the ESC character), direction marks, zero-width characters and soft hyphens.
- Lines that `local-pdf` writes itself begin with fixed marks: `[local-pdf:`, `[Text from the PDF`, `[Returned pages`, `[Page N was cut`, `[outline cut`, `[output limit`, `<!-- Page` and `--- Page N`. If such a mark comes from a document or an error message, its first character is replaced by `(` or `~`. This also works for marks in other letter case, in full-width forms, with accents, with other dashes, with emphasis (`*`), and with spaces, line breaks or invisible characters inside. The tests cover the title, headings, captions, tables, page text, search results and the text from pdftotext.

## What it does not protect

- **Look-alike text.** Letters of other alphabets that look like Latin ones are not recognised in marks. Other sentences that sound like this program, such as a line `Run ID: ...`, are printed as they are. Pictures of pages are not changed at all.
- **Prompt injection.** The text and pictures of a PDF reach the model. Marking them as data does not stop a model from following them. Use an agent without shell, file access and network tools for untrusted PDFs.
- **Access to files.** `local-pdf` and `local-pdf-mcp` can open every PDF that your user account can read. The MCP server has no list of allowed folders. Do not offer it to people or agents that must not read those files.
- **Flaws in the parsers.** pdf-inspector and poppler parse the file with your user rights and without a sandbox. Keep both up to date.
- **Memory and time of pdf-inspector.** A small file can unpack to much more data. pdf-inspector itself has no time limit on the command line; the MCP server stops a call after 10 minutes.
- **Traces on disk.** tmpfs can be swapped to disk by the system. A folder set with `LOCAL_PDF_PAGES_DIR` can be on a disk. Agents may store chats.
