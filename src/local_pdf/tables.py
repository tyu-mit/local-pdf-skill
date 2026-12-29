"""Find Markdown tables and repair cells that pdf-inspector merged."""

import re

MARKDOWN_TABLE = re.compile(r"(?:^\|.*(?:\n|\Z))+", re.MULTILINE)
MERGED_CELL = re.compile(r"^-?[\d.,]+%?(?: -?[\d.,]+%?)+$")  # several numbers in one table cell
GROUPED_NUMBER = re.compile(r"(?<![\d.,])\d{1,3} \d{3}(?!\d)")  # "1 234" can be one number or two
MERGED_NOTE = "some table cells look merged or shifted and were left as they are; check the numbers with render"
REPAIRED_NOTE = "merged table cells were split again; check important numbers with render"


def split_merged_cells(row: list[str]) -> list[str] | None:
    """['x', '', '84 2.35'] -> ['x', '84', '2.35']: numbers of empty cells that ended up in the next cell.

    None if that is not certain.
    """
    cells, empty = [], 0
    for cell in row:
        numbers = cell.split() if MERGED_CELL.match(cell) else [cell]
        if GROUPED_NUMBER.search(cell):  # "1 234" beside a cell that may really be blank
            return None
        if not cell:
            empty += 1
        elif len(numbers) == empty + 1:
            cells += numbers
            empty = 0
        else:
            return None
    return cells if not empty else None


def fix_merged_cells(text: str) -> tuple[str, list[str], list[set[str]]]:
    """Repair tables in which pdf_inspector put two columns into one cell and left the cell before it empty.

    Returns (text, notes, the cells with letters of every table that needs a check). The last set is empty for a table
    of numbers only. A table with one uncertain row stays as it is.
    """
    notes, doubtful = [], []

    def fix(table: re.Match) -> str:
        lines = table[0].splitlines()
        rows = [
            [cell.strip() for cell in line.strip().strip("|").split("|")] if "||" in line or "| |" in line else None
            for line in lines
        ]
        merged = [i for i, row in enumerate(rows) if row and any(MERGED_CELL.match(cell) for cell in row)]
        if not merged:
            return table[0]
        doubtful.append({cell.strip() for line in lines for cell in line.split("|") if re.search(r"[^\W\d_]", cell)})
        repaired = {i: split_merged_cells(rows[i]) for i in merged}
        note = REPAIRED_NOTE if all(repaired.values()) else MERGED_NOTE
        if note not in notes:
            notes.append(note)
        if note == MERGED_NOTE:
            return table[0]
        for i, cells in repaired.items():
            lines[i] = f"|{'|'.join(cells)}|"
        return "\n".join(lines) + ("\n" if table[0].endswith("\n") else "")

    return MARKDOWN_TABLE.sub(fix, text), notes, doubtful
