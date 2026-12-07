#!/usr/bin/env python3
"""gather_reference_terms — inbound glossary-link resolver.

Scan a documentation tree (default ``docs/``) for inbound ``glossary.md#<slug>`` fragment
links, resolve each link's **path** relative to the file that holds it (as GitHub does) to
find the glossary it targets, check that the linking file lies inside the **scope that
glossary governs** (its ``governs:`` declaration, via ``glossarian.scope``), build the set of
anchors the glossary actually exposes (``github_slug`` of every ATX heading, via
``glossarian.model``), and **fail when any reference does not fully resolve** — a missing
glossary file, a file that is not a glossary, an unsafe scope, a linking file outside the
scope, or a slug on no heading. The link-integrity complement of ``glossary_format_check``.

Several glossaries may coexist in one tree (v3); each link is checked against the one its
path names. ``--glossary PATH`` narrows the report to the references that target that file.

A glossary file is named ``glossary.md`` or ``<name>_glossary.md`` (v4), so one directory can
hold several. A ``<name>_glossary.md#<slug>`` link is a reference when its path stays inside
the linking file's repository and names either no file (``missing-glossary``) or a glossary
that declares ``governs``; a URL, a path out of the repository, and an existing file that is
not such a glossary are not references and are never reported (contract behavior 2b).

A glossary may import others (v4, ``glossarian.imports``). A document may then link to a
glossary that a glossary governing the document imports, so a shared glossary can govern
only its own directory and still be linked from the whole project. A link that misses
because its term lives in a glossary the target imports is still unresolved, and carries a
hint naming that glossary.

Read-only except for one optional, never-overwriting ``--json FILE`` artifact. Never edits
any documentation or glossary file. The exit code is the load-bearing signal:
  0 = every reference resolves · 1 = read OK but one or more do not ·
  2 = path/JSON-target/usage error.

Built against contract v4: v3 + imports extend who may link, moved-term hints,
``<name>_glossary.md`` file names.
Companion contract: contracts/gather_reference_terms_contract.md
Tests:              tests/test_gather_reference_terms.py
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from glossarian import github_slug, imports, model, scope

DEFAULT_DOCS_ROOT = "docs"
DEFAULT_VERBOSE_N = 3

# The framed-block rule rendered above/below each --verbose source-context window.
_FRAME = "    " + "-" * 26

# An inbound glossary reference: an optional path prefix, a glossary file name (`glossary.md`
# or `<name>_glossary.md`, the rule of `imports.is_glossary_name`), then `#<fragment>`. The
# name is `imports.GLOSSARY_NAME_PATTERN`, the same expression the predicate uses. The
# fragment runs to the first link-terminating character (whitespace, a paren/bracket/angle, a
# quote, a backtick, `#`, or NUL). The leading negative lookbehind keeps `myglossary.md#x` from
# matching as a bare `glossary.md#x`, and makes a `<name>` start where its run of name
# characters starts. The path prefix (`./`, `../`, `sub/`, ...) is resolved against the linking file's
# directory (v3).
_LINK_CHARS = r"[^\s()<>\"'`#\[\]\x00]"
_GLOSSARY_REF = re.compile(
    rf"(?<![\w.\-])(?P<prefix>(?:{_LINK_CHARS}*/)?)(?P<name>{imports.GLOSSARY_NAME_PATTERN})#(?P<frag>{_LINK_CHARS}+)"
)

_REF_LITERAL = "glossary.md#"  # every reference holds this text

# What may stand directly before a `<name>_glossary.md` link: the start of the line, whitespace,
# a character that cannot be part of a link other than `#` (`(`, `<`, a quote, ...), or one of
# `:` `=` `*` `|`. Anything else (`%`, `+`, `#`, ...) means the match is the tail of a longer
# path or URL.
_LINK_LEAD = re.compile(r"[\s()<>\"'`\[\]\x00:=*|]")


_NUMBERISH = re.compile(r"-?\d+")

# Reference statuses, in the order the text report explains them.
RESOLVED = "resolved"
MISSING_GLOSSARY = "missing-glossary"  # the link's path names no file
NOT_A_GLOSSARY = "not-a-glossary"  # the file exists but its front matter lacks `id: glossary`
INVALID_SCOPE = "invalid-scope"  # the glossary's `governs` is absent or unsafe (see glossary.error)
OUT_OF_SCOPE = "out-of-scope"  # the linking file is not inside the glossary's governed scope
UNRESOLVED_ANCHOR = "unresolved-anchor"  # the glossary has no heading with this slug


# --------------------------------------------------------------------------- #
# Errors / findings structures                                                 #
# --------------------------------------------------------------------------- #


class _Exit2(Exception):
    """A path / JSON-target / usage failure that maps to exit code 2."""

    def __init__(self, msg: str) -> None:
        super().__init__(msg)
        self.msg = msg


@dataclass
class Reference:
    file: str
    line: int
    status: str  # one of the statuses above
    hint: str | None = None  # v4: where an unresolved slug is defined, when an import defines it


@dataclass
class TermFinding:
    glossary: str  # display path of the glossary the links name (normalised, as linked)
    slug: str
    references: list[Reference]  # sorted by (file, line)

    @property
    def key(self) -> str:
        return f"{self.glossary}#{self.slug}"

    @property
    def resolved(self) -> bool:
        return all(r.status == RESOLVED for r in self.references)

    @property
    def status(self) -> str:
        """The worst status among the references (RESOLVED only when all resolve)."""
        for r in self.references:
            if r.status != RESOLVED:
                return r.status
        return RESOLVED


@dataclass
class GlossaryInfo:
    """What the resolver learned about one linked glossary file."""

    path: str  # display path
    exists: bool
    is_glossary: bool = False
    anchors: set[str] = field(default_factory=set)
    governs: str | None = None  # the raw `governs` value, when declared
    scope: Path | None = None  # the resolved scope directory, when valid
    error: str | None = None  # why the scope is invalid, when it is
    imports: list[str] = field(default_factory=list)  # v4: display paths of every glossary it imports
    imported_terms: dict[str, str] = field(default_factory=dict)  # v4: term slug -> importing-side display path
    unreadable: Exception | None = None  # the read or decode error, when the file could not be read
    opened: bool = False  # the file was read (so every path that reaches it describes the same glossary)


@dataclass
class Findings:
    docs_root: str
    glossary_filter: str | None  # the --glossary argument, when given
    files: list[str]  # sorted scanned (non-archived) files
    glossaries: dict[str, GlossaryInfo]  # display path -> info, for every linked glossary
    terms: list[TermFinding]  # sorted by (glossary, slug)


@dataclass
class Args:
    docs_root: str = DEFAULT_DOCS_ROOT
    glossary: str | None = None  # None = report every linked glossary
    repo_root: str | None = None
    quiet: bool = False
    failures: bool = False
    terms_only: bool = False
    verbose_n: int | None = None  # None = not requested
    debug: bool = False
    json_requested: bool = False
    json_file: str | None = None  # None + json_requested => JSON to stdout


# --------------------------------------------------------------------------- #
# Argument parsing (manual: --verbose [N] and --json [FILE] have optional args) #
# --------------------------------------------------------------------------- #


def _parse_verbose_n(s: str) -> int:
    if not _NUMBERISH.fullmatch(s):
        raise _Exit2(f"--verbose N must be a non-negative integer (got {s!r})")
    val = int(s)
    if val < 0:
        raise _Exit2(f"--verbose N must be non-negative (got {val})")
    return val


USAGE = """\
Usage: glossarian-gather [DOCS_ROOT] [--glossary PATH] [--repo-root DIR] [--failures]
                         [--terms-only | --verbose [N]] [--json [FILE]] [--debug] [--quiet]
       glossarian-gather -h | --help

Resolve inbound glossary.md#slug and <name>_glossary.md#slug links under DOCS_ROOT (default
docs/). Each link's path is resolved relative to the file holding it; the linking file must
lie inside the scope that glossary governs (`governs:` under its ## Governance), and the
slug must match one of the glossary's headings. Read-only except for --json FILE (never
overwrites).

Options:
  --glossary PATH   report only the references that target this glossary file
  --repo-root DIR   the repository root: no `governs` scope, import, <name>_glossary.md
                    link, or symlinked link target may leave it (default: the nearest
                    ancestor containing `.git`)
  --failures        list only unresolved terms
  --terms-only      term names only, no file:line references (excludes --verbose)
  --verbose [N]     quote N source lines of context around each reference (default 3)
  --json [FILE]     emit findings as JSON to stdout, or to FILE (must not exist)
  --debug           trace files/refs/resolutions to stderr
  --quiet           print nothing; rely on the exit code
  -h, --help        show this help and exit 0

Exit codes: 0 all links resolve, 1 unresolved links, 2 path/JSON-target/usage error."""


def _parse_args(argv: list[str]) -> Args:
    a = Args()
    docs_root_set = False
    i, n = 0, len(argv)
    while i < n:
        tok = argv[i]
        if tok == "--quiet":
            a.quiet = True
        elif tok == "--failures":
            a.failures = True
        elif tok == "--terms-only":
            a.terms_only = True
        elif tok == "--debug":
            a.debug = True
        elif tok == "--glossary" or tok.startswith("--glossary="):
            if "=" in tok:
                a.glossary = tok.split("=", 1)[1]
            else:
                i += 1
                if i >= n:
                    raise _Exit2("--glossary requires a path argument")
                a.glossary = argv[i]
        elif tok == "--repo-root" or tok.startswith("--repo-root="):
            if "=" in tok:
                a.repo_root = tok.split("=", 1)[1]
            else:
                i += 1
                if i >= n:
                    raise _Exit2("--repo-root requires a directory argument")
                a.repo_root = argv[i]
        elif tok == "--verbose" or tok.startswith("--verbose="):
            if "=" in tok:
                a.verbose_n = _parse_verbose_n(tok.split("=", 1)[1])
            elif i + 1 < n and _NUMBERISH.fullmatch(argv[i + 1]):
                i += 1
                a.verbose_n = _parse_verbose_n(argv[i])
            else:
                a.verbose_n = DEFAULT_VERBOSE_N
        elif tok == "--json" or tok.startswith("--json="):
            a.json_requested = True
            if "=" in tok:
                a.json_file = tok.split("=", 1)[1]
            elif i + 1 < n and not argv[i + 1].startswith("-"):
                i += 1
                a.json_file = argv[i]
            # else: JSON to stdout
        elif tok.startswith("--"):
            raise _Exit2(f"unknown option: {tok}")
        else:
            if docs_root_set:
                raise _Exit2(f"unexpected extra positional argument: {tok}")
            a.docs_root = tok
            docs_root_set = True
        i += 1
    return a


# --------------------------------------------------------------------------- #
# Scan / resolve                                                               #
# --------------------------------------------------------------------------- #


def _stored_as_written(path: Path) -> bool:
    """Whether `path`'s directory holds an entry spelled exactly like its last component. A
    directory that cannot be listed counts as holding it (the read reports any problem)."""
    try:
        return path.name in os.listdir(path.parent)
    except OSError:
        return True


def _symlink_on_the_way(doc_dir: Path, target: Path) -> Path | None:
    """The first symlink a link's path descends through (the one nearest the linking file), or None.

    Only the components below the directory where the link stops climbing (`..`) are looked
    at, so a symlink above the linking file (a checkout reached through `/tmp`) does not count.
    """
    start, end = os.path.abspath(doc_dir), os.path.abspath(target)
    try:
        cur = Path(os.path.commonpath([start, end]))
    except ValueError:  # no common ancestor (another drive)
        return None
    for part in Path(os.path.relpath(end, cur)).parts:
        if part in (".", ".."):
            continue
        cur = cur / part
        if cur.is_symlink():
            # Everything after it is wherever it leads; the file reached is held to this one.
            return cur
    return None


def _load_glossary(
    display: str, path: Path, repo_root: Path | None, symlink: Path | None, dbg: Callable[[str], None]
) -> GlossaryInfo:
    """Read one linked glossary: its anchors and its governed scope (or why it has none).

    `path` is the link's path as written (normalized); `symlink` is the first symlink that
    path descends through, when there is one.
    """
    if not path.is_file():
        dbg(f"glossary {display}: missing")
        return GlossaryInfo(path=display, exists=False)
    real = path.resolve()
    may_list = True
    if symlink is not None:
        # The file a symlink leads to must itself have a glossary file name and lie inside the
        # repository that holds the symlink. Anything else is not opened (the same rule as an
        # import and as the behavior-4b walk). With no repository root only the name is checked.
        root = repo_root.resolve() if repo_root is not None else scope.find_repo_root(symlink.parent)
        if not imports.is_glossary_name(real.name) or (root is not None and not real.is_relative_to(root)):
            dbg(f"glossary {display}: reached through the symlink {symlink}, to {real}; not opened")
            return GlossaryInfo(
                path=display,
                exists=True,
                error=(
                    f"reached through a symlink to {real}, which is not a file named `glossary.md` or "
                    "`<name>_glossary.md` inside the repository root"
                ),
            )
        may_list = root is not None and path.parent.resolve().is_relative_to(root)
    if path.name != imports.GLOSSARY_BASENAME and may_list and not _stored_as_written(path):
        # A case-insensitive filesystem matched another spelling; on GitHub the link is broken.
        dbg(f"glossary {display}: stored under another spelling; missing")
        return GlossaryInfo(path=display, exists=False)
    try:
        gtext = real.read_text(encoding="utf-8", newline="")
    except (OSError, UnicodeDecodeError) as exc:
        # The caller decides: a `glossary.md` link ends the run (exit 2); a `<name>_glossary.md`
        # link is not a reference (behavior 2b).
        dbg(f"glossary {display}: cannot be read as UTF-8 text")
        return GlossaryInfo(path=display, exists=True, error="cannot be read as UTF-8 text", unreadable=exc)
    gmodel = model.parse(gtext)
    info = GlossaryInfo(path=display, exists=True, opened=True)
    if gmodel.frontmatter.get("id") != "glossary":
        info.error = "front matter does not declare `id: glossary`"
        dbg(f"glossary {display}: not a glossary")
        return info
    info.is_glossary = True
    info.anchors = {github_slug(ln.htext) for ln in gmodel.body if ln.is_heading}
    governs = gmodel.governance.fields.get(scope.GOVERNS_KEY) if gmodel.governance.present else None
    info.governs = governs
    if governs is None:
        info.error = "no `governs:` declared in the `## Governance` field block"
    else:
        try:
            info.scope = scope.resolve_scope(path, governs, repo_root)
        except scope.ScopeError as exc:
            info.error = str(exc)
    # v4: the glossaries it imports, and which of them defines each imported term (for hints).
    graph = imports.load(path, text=gtext, repo_root=repo_root)
    for node in graph.closure(graph.entry):
        info.imports.append(str(node.path))
        for block in node.model.definition_blocks:
            if isinstance(block, model.TermBlock):
                info.imported_terms.setdefault(block.slug, str(node.path))
    dbg(
        f"glossary {display}: {len(info.anchors)} heading anchors; scope={info.scope} "
        f"error={info.error} imports={info.imports}"
    )
    return info


def _importing_scopes(
    root: Path, repo_root: Path | None, dbg: Callable[[str], None]
) -> list[tuple[Path, frozenset[Path]]]:
    """Every glossary under `root` that imports others: (its governed scope, the resolved paths
    of every glossary it imports, directly or transitively).

    Walks `root` for files with a glossary file name (`glossary.md` or `<name>_glossary.md`),
    skipping dot-directories and never following a directory symlink. Such a file that is a
    symlink to a file outside `root`, or to a file with no glossary file name, is not opened. A
    file that is not a glossary, declares no imports, or has no valid `governs` scope
    contributes nothing.
    """
    found: list[tuple[Path, frozenset[Path]]] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for name in sorted(f for f in filenames if imports.is_glossary_name(f)):
            gpath = Path(dirpath) / name
            real = gpath.resolve()
            if not imports.is_glossary_name(real.name) or not real.is_relative_to(root):
                dbg(f"importing-glossary walk: skip {gpath} (a symlink out of {root} or to another file)")
                continue
            try:
                gtext = real.read_text(encoding="utf-8", newline="")
            except OSError, UnicodeDecodeError:
                continue
            gmodel = model.parse(gtext)
            if gmodel.frontmatter.get("id") != "glossary" or not imports.declared_imports(gmodel):
                continue
            governs = gmodel.governance.fields.get(scope.GOVERNS_KEY)
            if governs is None:
                continue
            try:
                governed = scope.resolve_scope(gpath, governs, repo_root)
            except scope.ScopeError:
                continue
            graph = imports.load(gpath, text=gtext, repo_root=repo_root)
            imported = frozenset(node.real for node in graph.closure(graph.entry))
            if imported:
                dbg(f"importing glossary {gpath}: governs {governed}, imports {len(imported)}")
                found.append((governed, imported))
    return found


def _scan(
    docs_root: Path, glossary_filter: str | None, repo_root: Path | None, dbg: Callable[[str], None]
) -> tuple[Findings, dict[str, list[str]]]:
    """Build the findings and a per-file line cache (for --verbose context)."""
    filter_real = Path(glossary_filter).resolve() if glossary_filter is not None else None
    glossaries: dict[str, GlossaryInfo] = {}  # display path -> info, for every referenced glossary
    # (path as written, first symlink it descends through) -> info: each written path is judged
    # by its own rules (symlinks, spelling), so no link's status depends on which link came first.
    loaded: dict[tuple[str, Path | None], GlossaryInfo] = {}
    symlinks: dict[tuple[Path, str], Path | None] = {}  # (linking file's directory, written path) -> symlink
    real_to_display: dict[Path, str] = {}  # an opened file -> the first referenced path that reached it
    references: dict[tuple[str, str], dict[tuple[str, int], tuple[str, str | None]]] = {}
    file_lines: dict[str, list[str]] = {}
    scanned: list[str] = []
    importing: dict[Path, list[tuple[Path, frozenset[Path]]]] = {}  # repository root -> importing glossaries

    doc_roots: dict[Path, Path | None] = {}  # a linking file's directory -> its repository root

    def root_of(doc: Path) -> Path | None:
        """The repository root of a linking file: `--repo-root`, else the nearest `.git` above it."""
        if doc.parent not in doc_roots:
            doc_roots[doc.parent] = repo_root.resolve() if repo_root is not None else scope.find_repo_root(doc.parent)
        return doc_roots[doc.parent]

    def governed_through_import(doc: Path, target_real: Path) -> bool:
        """True when a glossary that governs `doc` imports the glossary at `target_real` (v4)."""
        root = root_of(doc)
        if root is None:
            return False
        if root not in importing:
            importing[root] = _importing_scopes(root, repo_root, dbg)
        return any(
            target_real in imported and scope.governs_path(governed, doc) for governed, imported in importing[root]
        )

    for path in sorted(docs_root.rglob("*.md"), key=str):
        text = path.read_text(encoding="utf-8", newline="")
        if model.parse(text).frontmatter.get("archived", "").strip().lower() == "true":
            dbg(f"skip archived: {path}")
            continue
        fkey = str(path)
        scanned.append(fkey)
        lines = model.split_lines(text)
        file_lines[fkey] = lines
        for lineno, raw in enumerate(lines, start=1):
            if _REF_LITERAL not in raw:  # no reference can match without it; skips the pattern
                continue
            for m in _GLOSSARY_REF.finditer(raw):
                frag = m.group("frag")
                name = m.group("name")
                named = name != imports.GLOSSARY_BASENAME  # a `<name>_glossary.md` link: behavior 2b
                where = f"{m.group('prefix')}{name}#{frag} at {fkey}:{lineno}"
                if named and "://" in m.group("prefix"):
                    dbg(f"not a reference: {where} (a URL)")
                    continue
                if named and m.start() and not _LINK_LEAD.match(raw[m.start() - 1]):
                    dbg(f"not a reference: {where} (the tail of a longer path or URL)")
                    continue
                # A `<name>_glossary.md` link's directories are percent-decoded, as a browser would.
                prefix = unquote(m.group("prefix")) if named else m.group("prefix")
                if named and not prefix.isprintable():  # control, format (bidi), line-separator characters
                    dbg(f"not a reference: {where!r} (a non-printable character in the path)")
                    continue
                target = Path(os.path.normpath(path.parent / prefix / name))
                target_real = target.resolve()
                if filter_real is not None and target_real != filter_real:
                    dbg(f"skip reference to other glossary {target} at {fkey}:{lineno}")
                    continue
                doc_root = root_of(path)
                if named and (doc_root is None or not target_real.is_relative_to(doc_root)):
                    # Not opened, listed, or tested for existence: the path leaves the repository.
                    dbg(f"not a reference: {where} (outside the repository root, or no root)")
                    continue
                written = str(target)
                if (path.parent, written) not in symlinks:
                    symlinks[(path.parent, written)] = _symlink_on_the_way(path.parent, target)
                symlink = symlinks[(path.parent, written)]
                if (written, symlink) not in loaded:
                    loaded[(written, symlink)] = _load_glossary(written, target, repo_root, symlink, dbg)
                info = loaded[(written, symlink)]
                if named and info.exists and not (info.is_glossary and info.governs is not None):
                    dbg(f"not a reference: {where} ({written} is not a glossary that declares `governs`)")
                    continue
                if info.unreadable is not None:
                    raise info.unreadable  # a `glossary.md` that cannot be read ends the run (exit 2)
                # Paths that resolve to the same opened file are one glossary, listed under the first
                # of them; a path that was not opened (missing, or refused) is listed as written.
                # The status below is always this link's own.
                display = real_to_display.setdefault(target_real, written) if info.opened else written
                glossaries.setdefault(display, info)
                hint: str | None = None
                if not info.exists:
                    status = MISSING_GLOSSARY
                elif not info.is_glossary:
                    status = NOT_A_GLOSSARY
                elif info.scope is None:
                    status = INVALID_SCOPE
                elif not scope.governs_path(info.scope, path) and not governed_through_import(path, target_real):
                    status = OUT_OF_SCOPE
                elif frag not in info.anchors:
                    status = UNRESOLVED_ANCHOR
                    if frag in info.imported_terms:
                        hint = f"defined in {info.imported_terms[frag]}"
                else:
                    status = RESOLVED
                references.setdefault((display, frag), {})[(fkey, lineno)] = (status, hint)
                dbg(f"reference {display}#{frag} at {fkey}:{lineno}: {status}")

    terms: list[TermFinding] = []
    for (display, slug), refs in sorted(references.items()):
        ordered = [Reference(f, ln, st, hint) for (f, ln), (st, hint) in sorted(refs.items())]
        terms.append(TermFinding(glossary=display, slug=slug, references=ordered))

    findings = Findings(
        docs_root=str(docs_root),
        glossary_filter=glossary_filter,
        files=sorted(scanned),
        glossaries=dict(sorted(glossaries.items())),
        terms=terms,
    )
    return findings, file_lines


# --------------------------------------------------------------------------- #
# Rendering                                                                    #
# --------------------------------------------------------------------------- #


def findings_to_json(f: Findings) -> dict[str, Any]:
    """The machine contract shape (independent of the verbosity flags)."""
    resolved = sum(1 for t in f.terms if t.resolved)
    unresolved = len(f.terms) - resolved
    by_status: dict[str, int] = {}
    for t in f.terms:
        for r in t.references:
            by_status[r.status] = by_status.get(r.status, 0) + 1
    return {
        "docs_root": f.docs_root,
        "glossary": f.glossary_filter,
        "glossaries": {
            g.path: {
                "exists": g.exists,
                "is_glossary": g.is_glossary,
                "anchor_count": len(g.anchors),
                "governs": g.governs,
                "scope": str(g.scope) if g.scope is not None else None,
                "error": g.error,
                "imports": g.imports,
            }
            for g in f.glossaries.values()
        },
        "files_scanned": len(f.files),
        "files": f.files,
        "terms": {
            t.key: {
                "glossary": t.glossary,
                "slug": t.slug,
                "resolved": t.resolved,
                "status": t.status,
                "reference_count": len(t.references),
                "references": [
                    {"file": r.file, "line": r.line, "status": r.status, "hint": r.hint} for r in t.references
                ],
            }
            for t in f.terms
        },
        "summary": {
            "files_scanned": len(f.files),
            "glossaries": len(f.glossaries),
            "terms_total": len(f.terms),
            "resolved": resolved,
            "unresolved": unresolved,
            "references_by_status": dict(sorted(by_status.items())),
            "result": "FAILED" if unresolved else "OK",
        },
    }


def _context_block(file_lines: dict[str, list[str]], ref: Reference, n: int) -> list[str]:
    """A framed, line-numbered window of `n` lines before/after the reference, clamped."""
    lines = file_lines.get(ref.file, [])
    total = len(lines)
    start = max(1, ref.line - n)
    end = min(total, ref.line + n) if total else ref.line
    width = len(str(end))
    block = [_FRAME]
    for no in range(start, end + 1):
        raw = lines[no - 1] if 1 <= no <= total else ""
        block.append(f"    {no:>{width}}  {raw}")
    block.append(_FRAME)
    return block


def render_text(
    f: Findings,
    file_lines: dict[str, list[str]],
    failures_only: bool,
    terms_only: bool,
    verbose_n: int | None,
) -> list[str]:
    resolved = [t for t in f.terms if t.resolved]
    unresolved = [t for t in f.terms if not t.resolved]
    out = [f"Scanning: {f.docs_root}"]
    if f.glossary_filter is not None:
        out.append(f"Glossary: {f.glossary_filter}")
    else:
        out.append(f"Glossaries: {len(f.glossaries)}")
    for g in f.glossaries.values():
        if not g.exists:
            out.append(f"  {g.path} — missing")
        elif g.error is not None:
            out.append(f"  {g.path} — {g.error}")
        else:
            imported = ""
            if g.imports:
                imported = f"; imports {len(g.imports)} glossar{'y' if len(g.imports) == 1 else 'ies'}"
            out.append(f"  {g.path} — governs {g.governs} ({len(g.anchors)} anchors{imported})")
    out.append("")

    groups: list[tuple[str, list[TermFinding]]] = []
    if not failures_only:
        groups.append(("Resolved", resolved))
    groups.append(("Unresolved", unresolved))

    for gi, (label, terms) in enumerate(groups):
        if gi > 0:
            while out and out[-1] == "":
                out.pop()
            out.append("")
        out.append(f"{label} ({len(terms)}):")
        for t in terms:
            tag = "" if t.resolved else f"  [{t.status}]"
            out.append(f"  {t.key}{tag}")
            if terms_only:
                continue
            for r in t.references:
                rtag = "" if t.resolved else f"  [{r.status}{'; ' + r.hint if r.hint else ''}]"
                out.append(f"    {r.file}:{r.line}{rtag}")
                if verbose_n is not None:
                    out.extend(_context_block(file_lines, r, verbose_n))
                    out.append("")

    while out and out[-1] == "":
        out.pop()
    out.append("")
    out.append(
        f"Files scanned: {len(f.files)} | Glossaries: {len(f.glossaries)} | "
        f"Terms resolved: {len(resolved)} | Terms unresolved: {len(unresolved)}"
    )
    out.append("FAILED" if unresolved else "OK")
    return out


# --------------------------------------------------------------------------- #
# JSON target guard / write                                                    #
# --------------------------------------------------------------------------- #


def _check_json_target(path: Path) -> None:
    """Fail fast (exit 2) before any scanning if the --json target is unusable."""
    if path.exists():
        raise _Exit2(f"--json target already exists (never overwritten): {path}")
    parent = path.parent
    if not parent.is_dir():
        raise _Exit2(f"--json target directory does not exist: {parent}")
    if not os.access(parent, os.W_OK):
        raise _Exit2(f"--json target directory is not writable: {parent}")


def _write_json(path: Path, obj: dict[str, Any]) -> None:
    try:
        with path.open("x", encoding="utf-8") as fh:
            json.dump(obj, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
    except OSError as exc:
        raise _Exit2(f"cannot write --json target {path}: {exc}") from exc


# --------------------------------------------------------------------------- #
# Driver                                                                       #
# --------------------------------------------------------------------------- #


def main(argv: list[str]) -> int:
    if "-h" in argv or "--help" in argv:
        print(USAGE)
        return 0
    quiet = "--quiet" in argv
    try:
        args = _parse_args(argv)
        quiet = args.quiet
        if args.verbose_n is not None and args.terms_only:
            raise _Exit2("--verbose and --terms-only are mutually exclusive")
        if args.json_file is not None:
            _check_json_target(Path(args.json_file))

        docs_root = Path(args.docs_root)
        if not docs_root.is_dir():
            raise _Exit2(f"docs_root is not a readable directory: {docs_root}")
        if args.glossary is not None and not Path(args.glossary).is_file():
            raise _Exit2(f"--glossary is not a readable file: {args.glossary}")
        repo_root = Path(args.repo_root) if args.repo_root is not None else None
        if repo_root is not None and not repo_root.is_dir():
            raise _Exit2(f"--repo-root is not a directory: {repo_root}")

        def dbg(msg: str) -> None:
            if args.debug and not quiet:
                print(f"[debug] {msg}", file=sys.stderr)

        try:
            findings, file_lines = _scan(docs_root, args.glossary, repo_root, dbg)
        except (FileNotFoundError, IsADirectoryError, PermissionError, UnicodeDecodeError, OSError) as exc:
            raise _Exit2(f"cannot read: {exc}") from exc

        if args.json_file is not None:
            _write_json(Path(args.json_file), findings_to_json(findings))
    except _Exit2 as e:
        if not quiet:
            print(f"error: {e.msg}", file=sys.stderr)
        return 2

    unresolved = sum(1 for t in findings.terms if not t.resolved)

    if not quiet:
        if args.json_requested and args.json_file is None:
            print(json.dumps(findings_to_json(findings), indent=2, ensure_ascii=False))
        else:
            print("\n".join(render_text(findings, file_lines, args.failures, args.terms_only, args.verbose_n)))

    return 1 if unresolved else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
