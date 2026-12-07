"""glossarian.model — structural parse of a glossary markdown document.

Turns glossary text into a typed *structural* model: the front-matter `key: scalar`
map, the fence-aware body lines, the heading skeleton, and the `## Definitions` section
parsed into typed blocks (term entries + stray content). It records what the document
*is* — not whether it is valid (that is `glossary_format_check`, which applies rules to
this model) and not the semantic term/alias/reserved/deprecated index the Sedric glossary
query tool layers on top (the `contracts.15` deliverable builds its index from this model).

This is the seam the package was extracted for: one parser, consumed by the standalone
linter today and by Sedric's runtime glossary tool tomorrow, so "structurally compliant"
and "parseable into Sedric's index" can never diverge.

Built against contract v4.
Companion contract: contracts/model_contract.md
Tests:              tests/test_model.py
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from glossarian.github_slug import github_slug

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_BOLD_RE = re.compile(r"^\*\*.+")  # a `**term**`-style bold paragraph (pre-migration shape)
_FIELD_FENCE_INFO = "glossary"  # info-string opening a term entry's typed field block


# --------------------------------------------------------------------------- #
# Typed structures                                                             #
# --------------------------------------------------------------------------- #


@dataclass
class Line:
    """One body line, tagged with ATX-heading info (headings inside code fences excluded)."""

    no: int  # 1-based line number in the source file
    raw: str
    is_heading: bool
    level: int  # heading level (0 when not a heading)
    htext: str  # heading text (empty when not a heading)

    @property
    def blank(self) -> bool:
        return self.raw.strip() == ""


@dataclass
class TermBlock:
    """A `###`-style term entry parsed under `## Definitions` (a candidate definition)."""

    heading_line: int  # 1-based line of the term heading
    level: int  # heading level actually found (expected 3)
    term: str  # the heading text
    slug: str  # github_slug(term)
    body_line_count: int  # non-blank, non-heading body lines (field block excluded; v2)
    followed_by_heading_without_blank: bool  # next sibling heading not separated by a blank line
    next_heading_line: int | None = None  # line of that next heading, when the above is true
    # v2 — the typed field block (```glossary ... ```) immediately under the heading.
    fields: dict[str, str] = field(default_factory=dict)  # parsed key: value lines ({} when absent)
    field_block_present: bool = False  # a ```glossary block was found right under the heading
    field_block_line: int | None = None  # 1-based line of the opening ```glossary fence
    field_block_unterminated: bool = False  # the ```glossary fence ran to section end with no close
    # v4 — the entry's extent: its last non-blank line (the heading line when nothing follows).
    end_line: int = 0


@dataclass
class StrayBlock:
    """Non-heading content inside `## Definitions` where a `###` term heading was expected."""

    line: int  # 1-based line where the stray content starts
    kind: Literal["bold", "orphan"]  # "bold" = a `**term**` (pre-migration) paragraph
    before_any_heading: bool  # appeared before the section's first term heading


Block = TermBlock | StrayBlock


@dataclass
class FieldItem:
    """One `key: value` line of a field block, with the line it was written on (v4)."""

    line: int  # 1-based line in the source file
    key: str
    value: str


@dataclass
class SectionFields:
    """The typed ```glossary field block directly under a `##` section heading (v3).

    Today only `## Governance` carries one (its `governs` scope declaration and, v4, its
    `imports`); the shape is the same as a term entry's block so one parser serves both.
    """

    present: bool = False  # a ```glossary block was found as the section's first non-blank content
    line: int | None = None  # 1-based line of the opening fence
    unterminated: bool = False  # the fence ran to the section end with no close
    fields: dict[str, str] = field(default_factory=dict)  # parsed key: value lines ({} when absent)
    # v4 — every key: value line in order, repeated keys kept (`fields` holds the last of each).
    items: list[FieldItem] = field(default_factory=list)


@dataclass
class ReservedTargetRow:
    """One data row of the table under `## Reserved Targets` (v3): the target it names."""

    line: int  # 1-based line of the row
    cell: str  # the first cell's raw text, stripped
    slug: str  # the `#slug` of the first link in the cell, else github_slug of the cell text


@dataclass
class GlossaryModel:
    """The structural model of a glossary document."""

    frontmatter: dict[str, str]  # narrow `key: scalar` map; empty when the block is malformed
    frontmatter_error: str | None  # message when the front-matter block is missing/unterminated
    body: list[Line]  # fence-aware tagged body lines (everything after the front matter)
    definitions_heading_line: int | None  # line of `## Definitions`, or None if absent
    definition_blocks: list[Block] = field(default_factory=list)
    # v3 — the Governance field block (carries `governs`) and the Reserved Targets rows.
    governance_heading_line: int | None = None
    governance: SectionFields = field(default_factory=SectionFields)
    reserved_targets_heading_line: int | None = None
    reserved_target_rows: list[ReservedTargetRow] = field(default_factory=list)

    def headings(self, level: int) -> list[Line]:
        """All body headings at the given level, in document order."""
        return [ln for ln in self.body if ln.is_heading and ln.level == level]

    def section_lines(self, name: str) -> list[Line] | None:
        """Body lines of the first `## <name>` section (heading excluded) up to the next `##`.

        None when no such section exists.
        """
        start = _section_start(self.body, name)
        if start is None:
            return None
        return _section_body(self.body, start)


# --------------------------------------------------------------------------- #
# Parsing                                                                      #
# --------------------------------------------------------------------------- #


def split_lines(text: str) -> list[str]:
    r"""The lines of a document, split the way `sed`, `grep`, and GitHub count them: at `\n`
    only, with one trailing `\r` dropped from each line (CRLF files). A form feed, U+2028, or
    any other character `str.splitlines` treats as a break stays inside its line, so line `N`
    here is line `N` of `sed -n 'Np'`. Every glossarian module splits with this function.
    """
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()  # the newline that ends the last line starts no further line
    return [ln[:-1] if ln.endswith("\r") else ln for ln in lines]


def _split_frontmatter(lines: list[str]) -> tuple[list[str], list[Line], str | None]:
    """Return (frontmatter_inner_lines, body_Line_records, error).

    error is a message string when the front-matter block is malformed, else None.
    Body records carry absolute (1-based) line numbers and fence-aware headings.
    """
    if not lines or lines[0].strip() != "---":
        return [], _scan_body(lines, start_no=1), "missing front matter (file must begin with '---')"
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            fm = lines[1:idx]
            body = _scan_body(lines[idx + 1 :], start_no=idx + 2)
            return fm, body, None
    return [], _scan_body(lines, start_no=1), "unterminated front matter (no closing '---')"


def _scan_body(body_lines: list[str], start_no: int) -> list[Line]:
    """Tag each body line, detecting ATX headings while ignoring fenced code blocks."""
    out: list[Line] = []
    in_fence = False
    fence_marker = ""
    for offset, raw in enumerate(body_lines):
        no = start_no + offset
        stripped = raw.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            marker = stripped[:3]
            if not in_fence:
                in_fence, fence_marker = True, marker
            elif stripped.startswith(fence_marker):
                in_fence, fence_marker = False, ""
            out.append(Line(no, raw, False, 0, ""))
            continue
        if not in_fence:
            m = _HEADING_RE.match(raw)
            if m:
                out.append(Line(no, raw, True, len(m.group(1)), m.group(2).strip()))
                continue
        out.append(Line(no, raw, False, 0, ""))
    return out


def _parse_frontmatter_scalars(fm: list[str]) -> dict[str, str]:
    """The narrow `key: scalar` subset used across the repo's docs tooling (no PyYAML)."""
    data: dict[str, str] = {}
    for raw in fm:
        s = raw.strip()
        if not s or s.startswith("#") or ":" not in s:
            continue
        key, _, val = s.partition(":")
        data[key.strip()] = val.strip().strip("'\"")
    return data


def _is_fence(ln: Line) -> bool:
    """A code-fence delimiter line (``` or ~~~), possibly with an info-string."""
    s = ln.raw.lstrip()
    return s.startswith("```") or s.startswith("~~~")


def _opens_field_block(ln: Line) -> bool:
    """The ```glossary opening fence of a term entry's typed field block."""
    s = ln.raw.lstrip()
    return s.startswith("```" + _FIELD_FENCE_INFO) or s.startswith("~~~" + _FIELD_FENCE_INFO)


def _parse_field_block(section: list[Line], start: int) -> tuple[list[FieldItem], int, bool]:
    """Parse a ```glossary field block starting at `start` (its opening fence).

    Returns (items, index_after_block, unterminated). Lines are the narrow `key: value`
    subset, one `FieldItem` each in order; a closing fence terminates the block. When the
    block runs to section end with no closing fence, `unterminated` is True (the linter
    surfaces a specific diagnostic rather than letting the whole section be silently
    swallowed as field lines).
    """
    items: list[FieldItem] = []
    k = start + 1
    n = len(section)
    while k < n and not _is_fence(section[k]):
        s = section[k].raw.strip()
        if s and not s.startswith("#") and ":" in s:
            key, _, val = s.partition(":")
            items.append(FieldItem(section[k].no, key.strip(), val.strip()))
        k += 1
    unterminated = k >= n  # reached section end without a closing fence
    if k < n:  # consume the closing fence
        k += 1
    return items, k, unterminated


def _parse_definition_blocks(section: list[Line]) -> list[Block]:
    """Walk the lines of the Definitions section into typed blocks (no validation here)."""
    blocks: list[Block] = []
    seen_heading = False
    i, n = 0, len(section)
    while i < n:
        ln = section[i]
        if ln.blank:
            i += 1
            continue
        if not ln.is_heading:
            kind: Literal["bold", "orphan"] = "bold" if _BOLD_RE.match(ln.raw.strip()) else "orphan"
            blocks.append(StrayBlock(line=ln.no, kind=kind, before_any_heading=not seen_heading))
            # consume to the next heading so a multi-paragraph stray is one block
            i += 1
            while i < n and not section[i].is_heading:
                i += 1
            continue

        # A heading inside the Definitions section: a (candidate) term entry.
        seen_heading = True
        j = i + 1

        # Optional typed field block, immediately under the heading (blank lines allowed first).
        k = j
        while k < n and section[k].blank:
            k += 1
        fields: dict[str, str] = {}
        field_block_present = False
        field_block_line: int | None = None
        field_block_unterminated = False
        if k < n and not section[k].is_heading and _opens_field_block(section[k]):
            field_block_present = True
            field_block_line = section[k].no
            items, k, field_block_unterminated = _parse_field_block(section, k)
            fields = {it.key: it.value for it in items}

        # Body: everything from here to the next heading (blank lines / tables / fences spanned).
        # A `**bold**` line that opens a new paragraph (preceded by a blank) is NOT body — it is
        # a suspected unconverted pre-migration entry, so the body stops there and the main loop
        # re-enters the stray branch on it. This keeps glossarian's central capability (catching
        # an unconverted `**bold**` entry sitting *between* converted `###` entries) alive under
        # the relaxed body, where blank lines no longer terminate a definition.
        body_count = 0
        m = k
        while m < n and not section[m].is_heading:
            if m > k and section[m - 1].blank and _BOLD_RE.match(section[m].raw.lstrip()):
                break
            if not section[m].blank:
                body_count += 1
            m += 1
        followed_by_heading = m < n and section[m].is_heading
        # The entry's last non-blank line (v4): the heading itself when nothing follows it.
        last = m - 1
        while last > i and section[last].blank:
            last -= 1
        # The block is "unterminated" when the line just before the next heading is non-blank.
        without_blank = followed_by_heading and m - 1 >= i and not section[m - 1].blank
        blocks.append(
            TermBlock(
                heading_line=ln.no,
                level=ln.level,
                term=ln.htext,
                slug=github_slug(ln.htext),
                body_line_count=body_count,
                followed_by_heading_without_blank=without_blank,
                next_heading_line=section[m].no if without_blank else None,
                fields=fields,
                field_block_present=field_block_present,
                field_block_line=field_block_line,
                field_block_unterminated=field_block_unterminated,
                end_line=section[last].no,
            )
        )
        i = m
    return blocks


def _section_start(body: list[Line], name: str) -> int | None:
    """Index in `body` of the first `## <name>` heading, or None."""
    return next((i for i, ln in enumerate(body) if ln.is_heading and ln.level == 2 and ln.htext == name), None)


def _section_body(body: list[Line], start: int) -> list[Line]:
    """Lines after the `##` heading at `start`, up to (excluding) the next `##` heading."""
    section: list[Line] = []
    for ln in body[start + 1 :]:
        if ln.is_heading and ln.level == 2:
            break
        section.append(ln)
    return section


def _parse_section_fields(section: list[Line]) -> SectionFields:
    """The optional ```glossary field block that is a section's first non-blank content (v3)."""
    k = 0
    while k < len(section) and section[k].blank:
        k += 1
    if k < len(section) and not section[k].is_heading and _opens_field_block(section[k]):
        items, _end, unterminated = _parse_field_block(section, k)
        fields = {it.key: it.value for it in items}
        return SectionFields(present=True, line=section[k].no, unterminated=unterminated, fields=fields, items=items)
    return SectionFields()


_ROW_SEPARATOR_RE = re.compile(r"^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")
_FIRST_LINK_FRAGMENT_RE = re.compile(r"\]\([^)\s]*#([^)\s]+)\)")
_INLINE_MARKUP = re.compile(r"[`*]")  # backticks and bold/italic stars; `_` is part of a term


def _parse_reserved_target_rows(section: list[Line]) -> list[ReservedTargetRow]:
    """Data rows of the first pipe table in the section: (line, first cell, target slug) (v3).

    The header row and the `|---|` separator are skipped. The slug is the fragment of the
    first link in the cell when there is one, else `github_slug` of the cell text with
    inline markup (backticks, bold/italic stars) removed.
    """
    rows: list[ReservedTargetRow] = []
    in_fence = False
    table_lines: list[Line] = []
    for ln in section:
        if _is_fence(ln):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if ln.raw.lstrip().startswith("|"):
            table_lines.append(ln)
    for i, ln in enumerate(table_lines):
        if i == 0 or _ROW_SEPARATOR_RE.match(ln.raw.strip()):
            continue  # header row / separator
        cells = ln.raw.strip().strip("|").split("|")
        cell = cells[0].strip() if cells else ""
        if not cell:
            continue
        m = _FIRST_LINK_FRAGMENT_RE.search(cell)
        if m:
            slug = m.group(1)
        else:
            text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", cell)  # a fragment-less link: keep its text
            slug = github_slug(_INLINE_MARKUP.sub("", text).strip())
        rows.append(ReservedTargetRow(line=ln.no, cell=cell, slug=slug))
    return rows


def parse(text: str) -> GlossaryModel:
    """Parse glossary markdown text into its structural model."""
    lines = split_lines(text)
    fm_inner, body, fm_error = _split_frontmatter(lines)
    frontmatter = _parse_frontmatter_scalars(fm_inner) if fm_error is None else {}

    m = GlossaryModel(frontmatter, fm_error, body, None, [])

    gov_start = _section_start(body, "Governance")
    if gov_start is not None:
        m.governance_heading_line = body[gov_start].no
        m.governance = _parse_section_fields(_section_body(body, gov_start))

    rt_start = _section_start(body, "Reserved Targets")
    if rt_start is not None:
        m.reserved_targets_heading_line = body[rt_start].no
        m.reserved_target_rows = _parse_reserved_target_rows(_section_body(body, rt_start))

    def_start = _section_start(body, "Definitions")
    if def_start is not None:
        m.definitions_heading_line = body[def_start].no
        m.definition_blocks = _parse_definition_blocks(_section_body(body, def_start))
    return m
