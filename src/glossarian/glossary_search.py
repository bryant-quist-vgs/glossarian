#!/usr/bin/env python3
"""glossary_search — find and display the terms of a glossary and everything it imports.

`glossarian-search [QUERY ...] [-g GLOSSARY]` lists or searches the `###` term entries of
the entry glossary and of every glossary it imports (`glossarian.imports`), and prints each
term under the path of the file that defines it, with the line of its heading. A composed
glossary has no single file to grep; this is the one place to ask what terms exist, what one
means, and which file to open. Three levels of detail: names (`--terms`), names with a
one-line definition (`--short`), whole entries (`--full`).

Read-only. Tolerant: an import that cannot be followed is a warning on stderr, and the
glossaries that did load are still searched. Exit codes:
  0 = something was printed · 1 = nothing matched · 2 = unreadable entry glossary / usage.

Built against contract v1.
Companion contract: contracts/glossary_search_contract.md
Tests:              tests/test_glossary_search.py
"""

from __future__ import annotations

import difflib
import os
import shlex
import sys
from dataclasses import dataclass, field
from pathlib import Path

from glossarian import imports, model
from glossarian.github_slug import github_slug
from glossarian.model import TermBlock

DEFAULT_GLOSSARY = "docs/glossary.md"
COMMAND = "glossarian-search"
ONE_LINE_LIMIT = 160  # characters of a body line shown when an entry has no `short:` field

USAGE = """\
Usage: glossarian-search [QUERY ...] [-g GLOSSARY] [--terms | --short | --full]
                         [--exact] [--text] [--repo-root DIR]
       glossarian-search --glossaries [-g GLOSSARY] [--repo-root DIR]
       glossarian-search -h | --help

List or search the terms of a glossary and of every glossary it imports. Each term is shown
under the path of the file that defines it, with the line of its heading, so you know which
file to open, edit, or link to. Read-only.

QUERY is plain text (not a pattern); several words are one phrase. It matches a term's name,
slug, or aliases, ignoring case. Without a QUERY every term is listed.

Detail (default: --terms without a QUERY, --short with one):
  --terms        term names only
  --short        names with a one-line definition (the entry's `short:` field, else the
                 first line of its body)
  --full         whole entries, each under `==> PATH:START-END #slug (...) <==`

Options:
  -g, --glossary PATH  the entry glossary (default: docs/glossary.md)
  --exact              only terms whose name, slug, or alias equals QUERY
  --text               also match QUERY inside each entry's text
  --glossaries         list the entry glossary and its imports as a tree, with term counts
  --repo-root DIR      the repository root no import may leave (default: nearest `.git`)
  -h, --help           show this help and exit 0

Output: one group per glossary file, then one line per term, `  LINE: term`:
  docs/glossary.md — entry glossary
    27: working agent — The agent that performs an item's work.
  docs/glossary/payments_glossary.md — imported by docs/glossary.md
    12: PAN — The card number printed on a payment card.
Read or edit an entry at PATH and LINE; link to it as PATH#slug (path relative to your file).

Examples:
  glossarian-search                      every term, names only
  glossarian-search --short              every term with its one-line definition
  glossarian-search pan                  terms whose name or alias contains "pan"
  glossarian-search --full --exact pan   the whole entry for the term (or alias) "pan"
  glossarian-search --text chargeback    also search inside definitions
  glossarian-search --glossaries         which glossary files there are
  glossarian-search -g kb/glossary.md working agent

Exit codes: 0 something was printed, 1 nothing matched, 2 unreadable glossary or bad usage."""

EXACT, PARTIAL, TEXT = 0, 1, 2  # match tiers, best first


class _Usage(Exception):
    """A usage or path error that maps to exit code 2."""


@dataclass
class Args:
    query: str = ""
    glossary: str | None = None  # None = DEFAULT_GLOSSARY
    repo_root: str | None = None
    detail: str | None = None  # "terms" | "short" | "full"; None = by default rule
    exact: bool = False
    text: bool = False
    glossaries: bool = False


@dataclass
class Entry:
    """One term entry, with the glossary that defines it."""

    node: imports.Node
    block: TermBlock
    aliases: list[str]
    lines: list[str]  # the entry's source lines, heading through last non-blank line
    tier: int = EXACT
    note: str = ""  # " (alias: X)" / " (text)" when the match was not through the name
    _text: str | None = field(default=None, repr=False)

    @property
    def text(self) -> str:
        if self._text is None:
            self._text = _norm("\n".join(self.lines))
        return self._text


# --------------------------------------------------------------------------- #
# Arguments                                                                    #
# --------------------------------------------------------------------------- #


def _value(argv: list[str], i: int, name: str) -> tuple[str, int]:
    """The value of option `name` at argv[i] (`--opt=value` or `--opt value`), and the next index."""
    tok = argv[i]
    if "=" in tok and tok.startswith("--"):
        return tok.split("=", 1)[1], i
    if i + 1 >= len(argv):
        raise _Usage(f"{name} requires a value")
    return argv[i + 1], i + 1


def parse_args(argv: list[str]) -> Args:
    a = Args()
    words: list[str] = []
    details: list[str] = []
    i, n = 0, len(argv)
    while i < n:
        tok = argv[i]
        if tok == "--":
            words.extend(argv[i + 1 :])
            break
        if tok in {"--terms", "--short", "--full"}:
            details.append(tok[2:])
        elif tok == "--exact":
            a.exact = True
        elif tok == "--text":
            a.text = True
        elif tok == "--glossaries":
            a.glossaries = True
        elif tok in {"-g", "--glossary"} or tok.startswith("--glossary="):
            a.glossary, i = _value(argv, i, "--glossary")
        elif tok == "--repo-root" or tok.startswith("--repo-root="):
            a.repo_root, i = _value(argv, i, "--repo-root")
        elif tok.startswith("-") and len(tok) > 1:
            raise _Usage(f"unknown option: {tok}")
        else:
            words.append(tok)
        i += 1
    a.query = " ".join(" ".join(words).split())
    if len(details) > 1:
        raise _Usage("choose one of --terms, --short, --full")
    a.detail = details[0] if details else None
    if a.glossaries and (a.query or a.exact or a.text or a.detail):
        raise _Usage("--glossaries takes no QUERY and no --terms/--short/--full/--exact/--text")
    if a.exact and not a.query:
        raise _Usage("--exact needs a QUERY")
    return a


# --------------------------------------------------------------------------- #
# Entries and matching                                                         #
# --------------------------------------------------------------------------- #


def _norm(s: str) -> str:
    """Case-folded, with every run of whitespace collapsed to one space."""
    return " ".join(s.split()).casefold()


def entries_of(graph: imports.ImportGraph) -> list[Entry]:
    """Every term entry of every glossary in the graph, in graph order then file order."""
    out: list[Entry] = []
    for node in graph.nodes:
        source = model.split_lines(node.text)
        for block in node.model.definition_blocks:
            if not isinstance(block, TermBlock):
                continue
            aliases = [a.strip() for a in block.fields.get("aliases", "").split(",") if a.strip()]
            out.append(Entry(node, block, aliases, source[block.heading_line - 1 : block.end_line]))
    return out


def one_line(e: Entry) -> str:
    """The entry's one-line definition: its `short:` field, else its first body line, cut."""
    short = e.block.fields.get("short", "").strip()
    if short:
        return short
    k = 1  # index into e.lines, after the heading
    if e.block.field_block_present and e.block.field_block_line is not None:
        k = e.block.field_block_line - e.block.heading_line + 1  # first line inside the block
        while k < len(e.lines) and not e.lines[k].lstrip().startswith(("```", "~~~")):
            k += 1
        k += 1  # past the closing fence
    for raw in e.lines[k:]:
        s = raw.strip()
        if s:
            return s if len(s) <= ONE_LINE_LIMIT else s[: ONE_LINE_LIMIT - 1].rstrip() + "…"
    return ""


def match(e: Entry, q: str, qslug: str) -> tuple[int, str] | None:
    """(tier, note) for the best way `e` matches the normalized query, or None."""
    name = _norm(e.block.term)
    if q == name or (qslug and qslug == e.block.slug):
        return EXACT, ""
    for alias in e.aliases:
        if q == _norm(alias):
            return EXACT, f" (alias: {alias})"
    if q in name or (qslug and qslug in e.block.slug):
        return PARTIAL, ""
    for alias in e.aliases:
        if q in _norm(alias):
            return PARTIAL, f" (alias: {alias})"
    if q in e.text:
        return TEXT, " (text)"
    return None


def select(entries: list[Entry], a: Args) -> tuple[list[Entry], bool]:
    """The entries to show for the query, tagged with tier and note, and whether the result is
    the text-match fallback (nothing matched by name)."""
    if not a.query:
        return entries, False
    q, qslug = _norm(a.query), github_slug(a.query)
    matched: list[Entry] = []
    for e in entries:
        m = match(e, q, qslug)
        if m is not None:
            e.tier, e.note = m
            matched.append(e)
    if a.exact:
        return [e for e in matched if e.tier == EXACT], False
    by_name = [e for e in matched if e.tier != TEXT]
    if a.text:
        return matched, False
    if by_name:
        return by_name, False
    return matched, bool(matched)


def closest(entries: list[Entry], query: str) -> list[str]:
    """Up to five names near the query: a term as written, an alias as `ALIAS (alias of TERM)`."""
    shown: dict[str, str] = {}
    for e in entries:
        shown.setdefault(_norm(e.block.term), e.block.term)
        for alias in e.aliases:
            shown.setdefault(_norm(alias), f"{alias} (alias of {e.block.term})")
    return [shown[k] for k in difflib.get_close_matches(_norm(query), list(shown), n=5, cutoff=0.6)]


# --------------------------------------------------------------------------- #
# Rendering                                                                    #
# --------------------------------------------------------------------------- #


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _role(graph: imports.ImportGraph, node: imports.Node) -> str:
    if node is graph.entry:
        return "entry glossary"
    return f"imported by {node.imported_by[0]}" if node.imported_by else "imported"


def _groups(graph: imports.ImportGraph, shown: list[Entry]) -> list[tuple[imports.Node, list[Entry]]]:
    """The shown entries grouped by defining glossary, in graph order; best matches first."""
    out: list[tuple[imports.Node, list[Entry]]] = []
    for node in graph.nodes:
        group = sorted((e for e in shown if e.node is node), key=lambda e: (e.tier, e.block.heading_line))
        if group:
            out.append((node, group))
    return out


def render_list(graph: imports.ImportGraph, shown: list[Entry], with_definition: bool) -> list[str]:
    out: list[str] = []
    for node, group in _groups(graph, shown):
        out.append(f"{node.path} — {_role(graph, node)}")
        width = len(str(max(e.block.heading_line for e in group)))
        for e in group:
            line = f"  {e.block.heading_line:>{width}}: {e.block.term}{e.note}"
            if with_definition:
                definition = one_line(e)
                if definition:
                    line += f" — {definition}"
            out.append(line)
    return out


def render_full(graph: imports.ImportGraph, shown: list[Entry]) -> list[str]:
    out: list[str] = []
    for node, group in _groups(graph, shown):
        for e in group:
            b = e.block
            out.append(f"==> {node.path}:{b.heading_line}-{b.end_line} #{b.slug} ({_role(graph, node)}) <==")
            out.extend(e.lines)
            out.append("")
    return out


def render_tree(graph: imports.ImportGraph) -> list[str]:
    """The entry glossary and its imports, each once, indented under its first importer: the
    glossary the listings name in `imported by …`. The graph's node order is already the
    pre-order of that tree (each glossary is listed after the one that first imported it), so
    one pass sets every depth and nothing recurses."""
    out: list[str] = []
    depth: dict[Path, int] = {}
    for node in graph.nodes:
        if node is graph.entry or not node.imported_by:
            depth[node.path] = 0
        else:
            depth[node.path] = depth.get(node.imported_by[0], 0) + 1
        count = sum(1 for b in node.model.definition_blocks if isinstance(b, TermBlock))
        label = "entry glossary, " if node is graph.entry else ""
        out.append(f"{'  ' * depth[node.path]}{node.path} — {label}{_plural(count, 'term', 'terms')}")
    return out


# --------------------------------------------------------------------------- #
# Driver                                                                       #
# --------------------------------------------------------------------------- #


def _command(a: Args) -> str:
    """The command name plus the `-g` and `--repo-root` the caller used, shell-quoted, for
    pointers the caller can paste."""
    parts = [COMMAND]
    if a.glossary is not None:
        parts += ["-g", shlex.quote(a.glossary)]
    return " ".join(parts + _repo_root_flag(a))


def _repo_root_flag(a: Args) -> list[str]:
    return [] if a.repo_root is None else ["--repo-root", shlex.quote(a.repo_root)]


def main(argv: list[str]) -> int:
    """Run the command. A reader that closes the pipe early (`glossarian-search | head`) ends
    the run quietly with exit 0: what it asked for was printed."""
    try:
        rc = _run(argv)
        sys.stdout.flush()
        return rc
    except BrokenPipeError:
        # Point stdout at the null device so the interpreter's exit-time flush cannot raise again.
        try:
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        except OSError, ValueError:
            pass
        return 0


def _run(argv: list[str]) -> int:
    # A terminal or pipe that cannot encode `—`, `→`, or a term's own characters gets `?` in
    # their place, never a traceback.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="replace")
    before_dashes = argv[: argv.index("--")] if "--" in argv else argv
    if "-h" in before_dashes or "--help" in before_dashes:
        print(USAGE)
        return 0
    try:
        a = parse_args(argv)
        path = Path(a.glossary if a.glossary is not None else DEFAULT_GLOSSARY)
        repo_root = Path(a.repo_root) if a.repo_root is not None else None
        if repo_root is not None and not repo_root.is_dir():
            raise _Usage(f"--repo-root is not a directory: {repo_root}")
        try:
            graph = imports.load(path, repo_root=repo_root)
        except (OSError, UnicodeDecodeError) as exc:
            hint = "" if a.glossary is not None else "; pass -g PATH to name the entry glossary"
            raise _Usage(f"cannot read {path}: {exc}{hint}") from exc
        if graph.entry.model.frontmatter.get("id") != "glossary":
            raise _Usage(f"{path} is not a glossary (its front matter does not declare `id: glossary`)")
    except _Usage as exc:
        print(f"error: {exc}", file=sys.stderr)
        print(f"Run `{COMMAND} --help` for usage and examples.", file=sys.stderr)
        return 2

    problems = [(node, edge) for node in graph.nodes for edge in node.edges if edge.code is not None]
    for node, edge in problems:
        print(f"warning: {node.path}:{edge.line}: {edge.error}", file=sys.stderr)
    if problems:
        check = " ".join(["glossarian-check", shlex.quote(str(path)), *_repo_root_flag(a)])
        print(f"warning: some imports were skipped; run `{check}` for the full report", file=sys.stderr)

    entries = entries_of(graph)
    files = _plural(len(graph.nodes), "glossary", "glossaries")

    if a.glossaries:
        print("\n".join(render_tree(graph)))
        print(f"\n{_plural(len(entries), 'term', 'terms')} in {files}.")
        return 0

    shown, text_fallback = select(entries, a)
    if not shown:
        total = f"{_plural(len(entries), 'term', 'terms')} in {files}"
        if not a.query:
            print(f"no terms defined ({total})")
            return 1
        if a.exact:
            print(f'no term, slug, or alias is exactly "{a.query}" ({total})')
        else:
            print(f'no term, alias, or entry text matches "{a.query}" ({total})')
        near = closest(entries, a.query)
        if near:
            print("closest: " + ", ".join(near))
        return 1

    detail = a.detail or ("short" if a.query else "terms")
    used = _plural(len({e.node.real for e in shown}), "glossary", "glossaries")
    if text_fallback:
        mention = "entry mentions" if len(shown) == 1 else "entries mention"
        print(f'no term or alias matches "{a.query}"; {len(shown)} {mention} it in the text:')
    if detail == "full":
        print("\n".join(render_full(graph, shown)))
        print(f"{_plural(len(shown), 'entry', 'entries')} from {used}.")
        return 0
    print("\n".join(render_list(graph, shown, with_definition=detail == "short")))
    if a.query:
        count = f'{_plural(len(shown), "match", "matches")} for "{a.query}" in {used}'
        print(f"\n{count}. Whole entry: {_command(a)} --full --exact <term>")
    else:
        more = "--full prints whole entries" if detail == "short" else "--short adds one-line definitions"
        print(f"\n{_plural(len(shown), 'term', 'terms')} in {used}. Add a QUERY to filter; {more}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
