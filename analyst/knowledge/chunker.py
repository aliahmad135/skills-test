# Split markdown docs by heading; keep tables in one piece.

import re
from dataclasses import dataclass

_MAX_CHARS = 1100
_MIN_CHARS = 200
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")


@dataclass
class Chunk:
    text: str
    source: str
    doc_title: str
    section: str
    chunk_index: int

    @property
    def chunk_id(self) -> str:
        return f"{self.source}::chunk-{self.chunk_index}"


def _is_table_row(line: str) -> bool:
    s = line.strip()
    return s.startswith("|") and s.endswith("|")


def _split_long_section(body: str) -> list[str]:
    blocks: list[str] = []
    current: list[str] = []
    in_table = False

    for line in body.splitlines():
        if _is_table_row(line):
            if not in_table and current:
                blocks.append("\n".join(current))
                current = []
            in_table = True
            current.append(line)
            continue
        if in_table:
            blocks.append("\n".join(current))
            current = []
            in_table = False
        if line.strip() == "":
            if current:
                blocks.append("\n".join(current))
                current = []
        else:
            current.append(line)
    if current:
        blocks.append("\n".join(current))

    chunks: list[str] = []
    buf = ""
    for block in blocks:
        candidate = f"{buf}\n\n{block}".strip() if buf else block
        if len(candidate) > _MAX_CHARS and buf:
            chunks.append(buf.strip())
            buf = block
        else:
            buf = candidate
    if buf.strip():
        chunks.append(buf.strip())

    merged: list[str] = []
    for piece in chunks:
        if merged and len(piece) < _MIN_CHARS:
            merged[-1] = f"{merged[-1]}\n\n{piece}"
        else:
            merged.append(piece)
    return merged


def chunk_markdown(text: str, source: str) -> list[Chunk]:
    lines = text.splitlines()
    doc_title = source
    stack: list[tuple[int, str]] = []
    sections: list[tuple[str, str]] = []
    body_lines: list[str] = []

    def crumb() -> str:
        return " > ".join(t for _, t in stack)

    def flush() -> None:
        body = "\n".join(body_lines).strip()
        if body:
            sections.append((crumb(), body))
        body_lines.clear()

    for line in lines:
        m = _HEADING.match(line)
        if m:
            flush()
            level = len(m.group(1))
            title = m.group(2).strip()
            if level == 1:
                doc_title = title
                stack = []
                continue
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, title))
        else:
            body_lines.append(line)
    flush()

    chunks: list[Chunk] = []
    idx = 0
    for section_name, body in sections:
        pieces = _split_long_section(body) if len(body) > _MAX_CHARS else [body]
        for piece in pieces:
            label = section_name or "(intro)"
            header = f"[{doc_title} — {label}]" if section_name else f"[{doc_title}]"
            chunks.append(
                Chunk(
                    text=f"{header}\n{piece}",
                    source=source,
                    doc_title=doc_title,
                    section=label,
                    chunk_index=idx,
                )
            )
            idx += 1
    return chunks
