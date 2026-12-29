# Security

## Report a problem

Please use GitHub private vulnerability reporting: open the "Security" tab of this repository and choose "Report a vulnerability". Do not open a public issue for a security problem.

Only the latest version gets fixes.

## What the program protects

- Poppler programs are started without a shell, with a time limit, and their files are removed if they fail.
- Pictures are in a folder with mode 0700. Symlinks and folders of other users are refused, and `clean` accepts only run IDs.
- File size, page count and rendered pixels are limited.
- Control characters and invisible direction marks are removed from the text of a document. The text cannot imitate the page marks and warnings of this program.

## What it does not protect

- **Prompt injection.** The text and pictures of a PDF reach the model. Marking them as data does not stop a model from following them. Use an agent without shell, file access and network tools for untrusted PDFs.
- **Access to files.** `local-pdf` and `local-pdf-mcp` can open every PDF that your user account can read. The MCP server has no list of allowed folders. Do not offer it to people or agents that must not read those files.
- **Flaws in the parsers.** pdf-inspector and poppler parse the file with your user rights and without a sandbox. Keep both up to date.
- **Memory and time of pdf-inspector.** A small file can unpack to much more data. pdf-inspector itself has no time limit on the command line; the MCP server stops a call after 10 minutes.
- **Traces on disk.** tmpfs can be swapped to disk by the system. A folder set with `LOCAL_PDF_PAGES_DIR` can be on a disk. Agents may store chats.
