# local-pdf

Read local PDF files in small steps, so that a language model spends little context on them. The repository holds:

- `local-pdf`, a command line tool with five commands: `inspect`, `search`, `read`, `render`, `clean`.
- An [agent skill](skills/local-pdf/SKILL.md) that tells an agent how to use the command.
- `local-pdf-mcp`, a local MCP server with the same five commands, for agents without a shell. It uses stdio and opens no network port.

Both programs work offline. They do no OCR; pages without text are flagged and can be rendered as pictures.

## Install

Poppler is a system program and is installed separately:

```sh
sudo apt install poppler-utils      # Debian, Ubuntu
brew install poppler                # macOS, see "Platforms"
```

Then install both commands with [uv](https://docs.astral.sh/uv/):

```sh
uv tool install "local-pdf-skill[mcp] @ git+https://github.com/tyu-mit/local-pdf-skill"
```

Leave out `[mcp]` if you only need the command line.

## Use

```sh
local-pdf inspect paper.pdf                                  # map: pages, headings, captions, flags
local-pdf search paper.pdf --query Celsius --query discarded # snippets with page and section
local-pdf read paper.pdf --pages 7,9 --tables                # only tables and captions
local-pdf read paper.pdf --pages 3-4                         # whole pages as Markdown
local-pdf render paper.pdf --pages 7 --part auto             # picture of the figure or doubtful table
local-pdf clean 20260131-120000-a1b2c3                       # delete the pictures of one render
```

`local-pdf COMMAND --help` lists all options.

`inspect` marks pages with these flags:

| Flag | Meaning |
|---|---|
| `FIGURE`, `TABLE`, `MATH` | the page holds a figure, a table or a formula |
| `TABLE-CHECK` | table cells looked merged; check the numbers with `render` |
| `OCR-NEEDED` | text is missing or unreliable, for example on a scan |
| `TEXT-LOSS` | part of the text could not be extracted |

## Set up an agent

### Skill, for agents with a shell

Copy the folder `skills/local-pdf` from a clone of this repository:

| Agent | Personal skill folder |
|---|---|
| Pi, Codex, Antigravity | `~/.agents/skills/local-pdf` |
| Claude Code | `~/.claude/skills/local-pdf` |

```sh
git clone https://github.com/tyu-mit/local-pdf-skill
mkdir -p ~/.agents/skills
cp -r local-pdf-skill/skills/local-pdf ~/.agents/skills/
```

### MCP server

| Agent | Command |
|---|---|
| Pi | `pi mcp add local-pdf -- local-pdf-mcp` |
| Codex | `codex mcp add local-pdf -- local-pdf-mcp` |
| Claude Code | `claude mcp add --transport stdio local-pdf -- local-pdf-mcp` |
| Antigravity | `agy mcp add local-pdf -- local-pdf-mcp` |

Other clients take this configuration:

```json
{ "mcpServers": { "local-pdf": { "command": "local-pdf-mcp" } } }
```

If the agent does not find the command, use the full path that `command -v local-pdf-mcp` prints.

The MCP tool `render` returns the pictures themselves, so the agent needs no access to files. One call returns at most 4 pictures of at most 3.5 MB each.

These commands and folders come from the documentation of the four agents. Not every combination was tried, see "Tests".

## Where pictures go

`render` writes PNG files to a private folder with one subfolder per run.

- **Linux with systemd:** `/run/user/<uid>/local-pdf-pages`, which is in RAM (tmpfs). The program checks this.
- **Everywhere else** (macOS, many containers): there is no default. Set `LOCAL_PDF_PAGES_DIR` to the absolute path of an existing folder. The program creates `local-pdf-pages` inside it. If that folder is not on tmpfs, the pictures are written to disk, and `render` says so.

Pictures stay until they are deleted:

- **One run:** `local-pdf clean RUN_ID`, or the MCP tool `clean` with `run_id`.
- **All runs older than 60 minutes (bulk cleanup):** `local-pdf clean` without a run ID, or the MCP tool `clean` with `all_old_runs: true`. `local-pdf clean --older-than MINUTES` sets a higher age. A bulk cleanup can delete pictures that another chat still needs, because the program cannot know that.

An empty run ID is an error, so `local-pdf clean "$ID"` deletes nothing if the variable is empty. Keep the quotes: without them the shell drops the empty argument, and the command is a bulk cleanup.

The MCP tool needs exactly one of its two arguments, and only the JSON value `true` starts a bulk cleanup, not the text `"true"` or the number 1. Every MCP tool refuses arguments that it does not know.

For the MCP server, set the variable in the `env` block of the server configuration.

## Limits

| Limit | Default | Setting |
|---|---|---|
| File size | 200 MB | `LOCAL_PDF_MAX_FILE_MB` |
| Pages of the document | 2,000 | `LOCAL_PDF_MAX_DOCUMENT_PAGES` |
| Size of a rendered page | 40 megapixels | `LOCAL_PDF_MAX_MEGAPIXELS` |
| Pages in one `render` | 4 | `--max-pages`, up to 20; fixed for MCP |
| Output of one command | 44,900 bytes and 1,790 lines | none |

The settings are environment variables with whole numbers. An A4 page at 300 dpi has 8.7 megapixels, and an A0 poster at 150 dpi has 35 megapixels. The page count comes from a quick look at the file before any text is extracted.

What the program cannot do:

- The output limit covers `local-pdf` only. An agent that runs other commands on the PDF can still fill its context.
- Values in charts can be misread by the model that looks at the picture. Check important numbers yourself.
- A page is flagged for lost text only if more than 30 % of its letters are missing.
- Some fonts cannot be decoded. Such a page is reported as having no text, even if other programs can read it.
- `search` ignores case and finds the text also inside longer words: `force` finds `Forces` and `reinforced`. It knows no synonyms. `--regex` allows patterns such as `\bforce\b`.
- Merged table cells are repaired only where the result is certain. Other cells stay as they are, with a warning.

## Privacy and safety

- Nothing is sent over the network by `local-pdf` or `local-pdf-mcp`. Your agent sends what it reads to its model, which may be a remote service.
- Agents may store chats on disk, with the text and pictures they opened.
- **Prompt injection is not prevented.** A PDF can hold text that tries to give orders to the model. The output is marked as data (in `inspect --json` by the first key, `notice`), and a model can still follow it. Read untrusted PDFs with an agent that has no shell, no file access and no network tools, through the MCP server.
- **The MCP server can open every PDF that your user account can read.** It has no list of allowed folders.

[SECURITY.md](SECURITY.md) has more details.

## Platforms

Tested on Linux x86-64 only. pdf-inspector also publishes wheels for Linux arm64 and for macOS (Intel and Apple silicon). Nobody has tested `local-pdf` there yet. Windows is not supported, because the program uses POSIX file locks and user IDs.

## Tests

The tests use PDFs that they generate themselves. No real paper is part of the tests. They cover the command line and the MCP protocol over stdio; they do not start any of the four agents.

## Credits

- [pdf-inspector](https://github.com/firecrawl/pdf-inspector) by Firecrawl extracts text and tables. It has the [MIT license](https://github.com/firecrawl/pdf-inspector/blob/main/LICENSE) and is installed as a dependency.
- [Poppler](https://poppler.freedesktop.org/) provides `pdftotext`, `pdfinfo` and `pdftoppm`. It has the [GPL](https://gitlab.freedesktop.org/poppler/poppler/-/blob/master/COPYING), see "License".
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) (MIT) is an optional dependency.

## License

`local-pdf` has the [MIT license](LICENSE).

It needs poppler, whose [README](https://gitlab.freedesktop.org/poppler/poppler/-/blob/master/README.md) says:

> Note that **Poppler is licensed under the GPL**, not the LGPL, so programs which call Poppler must be licensed under the GPL as well.

The facts about this project: it ships no poppler code, you install poppler yourself, and `local-pdf` starts `pdftotext`, `pdfinfo` and `pdftoppm` as separate processes. This is a description and no legal opinion. If the question matters for your use, get advice.
