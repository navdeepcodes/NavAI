"""A small, dependency-free markdown renderer for what Mike says.

Mike is a coding assistant as often as a conversationalist — lists, bold
emphasis and code are routine in a real answer, not an edge case. Qt's
QLabel understands a limited HTML4 subset (no markdown), so without this a
literal "**File**" or "- one\\n- two" was showing up on screen exactly as
typed: asterisks and dashes, unrendered. That reads as broken, not as a
product someone finished.

Deliberately not a full CommonMark implementation — just the handful of
constructs a local model's plain-text answers actually use: fenced code,
bold, italic, inline code, and bullet/numbered lists. Headings and tables
are rare enough in a short conversational answer that supporting them would
add surface area without adding much a real reply needs.
"""
from __future__ import annotations

import re
from html import escape

from ui.panel import style

_FENCE_RE = re.compile(r"```([a-zA-Z0-9_+-]*)\n?(.*?)```", re.DOTALL)
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*|__(.+?)__")
_ITALIC_RE = re.compile(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)")
_INLINE_CODE_RE = re.compile(r"`([^`]+)`")
_BULLET_RE = re.compile(r"^[-*]\s+(.*)$")
_NUMBERED_RE = re.compile(r"^(\d+)\.\s+(.*)$")


def render(text: str) -> str:
    """Raw model output -> inner HTML for a Qt RichText QLabel."""
    escaped = escape(text)

    blocks: list[str] = []
    escaped = _FENCE_RE.sub(lambda m: _stash_code_block(m, blocks), escaped)

    lines = escaped.split("\n")
    html_parts: list[str] = []
    list_buffer: list[str] = []
    list_tag: str | None = None
    para_buffer: list[str] = []

    def flush_paragraph() -> None:
        if para_buffer:
            html_parts.append(
                f'<p style="margin:0 0 8px 0;">{"<br>".join(para_buffer)}</p>'
            )
            para_buffer.clear()

    def flush_list() -> None:
        nonlocal list_tag
        if list_buffer:
            items = "".join(f"<li>{item}</li>" for item in list_buffer)
            html_parts.append(f'<{list_tag} style="margin:2px 0 10px 0;">{items}</{list_tag}>')
            list_buffer.clear()
        list_tag = None

    for raw_line in lines:
        line = raw_line.strip()

        if not line:
            flush_list()
            flush_paragraph()
            continue

        if line.startswith("__CODEBLOCK_"):
            flush_list()
            flush_paragraph()
            html_parts.append(line)
            continue

        bullet = _BULLET_RE.match(line)
        numbered = _NUMBERED_RE.match(line)

        if bullet:
            flush_paragraph()
            if list_tag != "ul":
                flush_list()
                list_tag = "ul"
            list_buffer.append(_inline(bullet.group(1)))
            continue

        if numbered:
            flush_paragraph()
            if list_tag != "ol":
                flush_list()
                list_tag = "ol"
            list_buffer.append(_inline(numbered.group(2)))
            continue

        flush_list()
        para_buffer.append(_inline(line))

    flush_list()
    flush_paragraph()

    joined = "".join(html_parts)
    for i, block in enumerate(blocks):
        joined = joined.replace(f"__CODEBLOCK_{i}__", block)
    return joined


def _stash_code_block(match: re.Match, blocks: list[str]) -> str:
    code = match.group(2).rstrip("\n")
    block_html = (
        f'<div style="background:{style.GROUND_SUNK};border:1px solid {style.HAIRLINE};'
        f'border-radius:8px;padding:10px 13px;margin:4px 0 10px 0;">'
        f'<pre style="margin:0;font-family:{style.mono_family()};font-size:12.5px;'
        f'line-height:150%;color:{style.INK_SOFT};white-space:pre-wrap;">{code}</pre></div>'
    )
    blocks.append(block_html)
    return f"__CODEBLOCK_{len(blocks) - 1}__"


def _inline(text: str) -> str:
    parts: list[str] = []
    text = _INLINE_CODE_RE.sub(lambda m: _stash_inline_code(m, parts), text)

    def bold_sub(m: re.Match) -> str:
        return f"<b>{m.group(1) or m.group(2)}</b>"

    text = _BOLD_RE.sub(bold_sub, text)
    text = _ITALIC_RE.sub(r"<i>\1</i>", text)

    for i, code in enumerate(parts):
        text = text.replace(f"\0IC{i}\0", code)
    return text


def _stash_inline_code(match: re.Match, parts: list[str]) -> str:
    code = (
        f'<code style="background:{style.GROUND_SUNK};color:{style.INK};'
        f'padding:1px 5px;border-radius:4px;font-family:{style.mono_family()};'
        f'font-size:0.92em;">{match.group(1)}</code>'
    )
    parts.append(code)
    return f"\0IC{len(parts) - 1}\0"
