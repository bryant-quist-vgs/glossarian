"""imports — the import graph of a glossary, shared across glossarian.

A glossary may import other glossaries with `imports:` lines in the field block under
`## Governance` (model contract v4). Each value is a path, **relative to the importing
glossary's own directory**, to another file named `glossary.md` or `<name>_glossary.md`
(so one directory can hold several). This module turns those
declarations into a loaded graph (the entry glossary, every glossary it imports directly or
transitively, and one edge per declaration) and enforces the rules every consumer relies on:

  1. an import names a file called `glossary.md` or `<name>_glossary.md` inside the repository root (the nearest
     ancestor holding `.git`, or an explicit `repo_root`), and
  2. an import cycle is recorded on the edge that closes it and never followed.

`glossary_format_check` reports the edge errors and validates every glossary in the graph;
`gather_reference_terms` uses it to decide which documents may link to an imported glossary;
`glossary_search` lists and searches the terms of every glossary in it. One loader, no drift.

Built against contract v1.
Companion contract: contracts/imports_contract.md
Tests:              tests/test_imports.py
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from glossarian import model, scope
from glossarian.model import GlossaryModel

IMPORTS_KEY = "imports"
GLOSSARY_BASENAME = "glossary.md"
# A glossary file name, as a regular expression: `glossary.md`, or `<name>_glossary.md` where
# `<name>` starts with a letter or digit and continues with letters, digits, `_`, `.`, `-`.
# `gather_reference_terms` builds its link pattern from this string, so a name an import
# accepts is a name a link can express.
GLOSSARY_NAME_PATTERN = r"(?:[^\W_][\w.\-]*_)?glossary\.md"
_GLOSSARY_NAME_RE = re.compile(GLOSSARY_NAME_PATTERN)
_NAME_RULE = f"`{GLOSSARY_BASENAME}` or `<name>_{GLOSSARY_BASENAME}`"
_DRIVE_RE = re.compile(r"^[A-Za-z]:")  # a Windows drive prefix is absolute on any platform

# Edge codes (also the linter's violation codes for the same problems).
INVALID = "import-invalid"  # the raw value is malformed
OUTSIDE_REPO = "import-outside-repo"  # resolves outside the repository root, or there is no root
MISSING = "import-missing"  # no file at the resolved path
UNREADABLE = "import-unreadable"  # the file cannot be read or decoded
NOT_A_GLOSSARY = "import-not-a-glossary"  # the file's front matter lacks `id: glossary`
CYCLE = "import-cycle"  # the import closes a cycle


class ImportPathError(ValueError):
    """An `imports` value that is malformed or breaks a safety rule. `str(exc)` is the reason."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code


@dataclass
class ImportDecl:
    """One declared import: a single path and the line it was written on."""

    line: int
    value: str


@dataclass
class Edge:
    """One declared import as loaded: the glossary it names, or why it could not be followed."""

    line: int
    value: str
    target: Node | None = None  # the imported glossary; None when the import failed
    code: str | None = None  # None when followed; otherwise one of the codes above
    error: str | None = None  # the human-readable reason, when `code` is set


@dataclass
class Node:
    """One glossary in the graph."""

    path: Path  # display path, usable from the caller's working directory
    real: Path  # resolved path (the identity of the glossary)
    text: str
    model: GlossaryModel
    edges: list[Edge] = field(default_factory=list)
    imported_by: list[Path] = field(default_factory=list)  # display paths of its importers


@dataclass
class ImportGraph:
    """The entry glossary and everything it imports."""

    entry: Node
    nodes: list[Node]  # entry first, then each imported glossary once, depth-first in declaration order

    def closure(self, node: Node) -> list[Node]:
        """Every glossary `node` imports, directly or transitively, excluding `node`, each once,
        depth-first in declaration order. Only followed imports count: an edge that failed or
        that closes a cycle contributes nothing, so a glossary's closure never contains a
        glossary that imports it."""
        seen: set[int] = {id(node)}
        out: list[Node] = []
        pending: list[Iterator[Edge]] = [iter(node.edges)]
        while pending:
            edge = next(pending[-1], None)
            if edge is None:
                pending.pop()
                continue
            target = edge.target
            if target is None or edge.code is not None or id(target) in seen:
                continue
            seen.add(id(target))
            out.append(target)
            pending.append(iter(target.edges))
        return out


def declared_imports(m: GlossaryModel) -> list[ImportDecl]:
    """The imports a glossary declares: every `imports:` line of the Governance field block,
    split on commas, in document order. A line with no value yields one empty declaration."""
    decls: list[ImportDecl] = []
    for item in m.governance.items:
        if item.key != IMPORTS_KEY:
            continue
        parts = [p.strip() for p in item.value.split(",")]
        values = [p for p in parts if p] or [""]
        decls.extend(ImportDecl(item.line, v) for v in values)
    return decls


def is_glossary_name(name: str) -> bool:
    """Whether `name` is a file name a glossary may have: exactly `glossary.md`, or
    `<name>_glossary.md`, `<name>` starting with a letter or digit and continuing with letters,
    digits, `_`, `.`, `-`. Compared as written (the case of `_glossary.md` matters)."""
    return _GLOSSARY_NAME_RE.fullmatch(name) is not None


def check_import_syntax(value: str) -> str | None:
    """Return a reason the raw `imports` value is malformed, or None when it is syntactically fine.

    Pure string check (no filesystem). Containment and existence are checked by `resolve_import`.
    """
    v = value.strip()
    if not v:
        return "`imports` must name a glossary file (e.g. `imports: glossary/payments_glossary.md`)"
    if v.startswith("~"):
        return f"`imports` must be relative to the glossary's directory, not home-relative ({v!r})"
    if "://" in v:
        return f"`imports` must be a filesystem path, not a URL ({v!r})"
    if Path(v).is_absolute() or v.startswith("/") or _DRIVE_RE.match(v):
        return f"`imports` must be relative to the glossary's directory, not absolute ({v!r})"
    if "\\" in v:
        return f"`imports` must use `/` as the path separator ({v!r})"
    if "\x00" in v:
        return "`imports` contains a NUL byte"
    if not is_glossary_name(v.rsplit("/", 1)[-1]):
        return f"`imports` must name a file called {_NAME_RULE} (found {v!r})"
    return None


def resolve_import(glossary_path: Path, value: str, repo_root: Path | None = None) -> Path:
    """Resolve an `imports` value against the importing glossary's resolved directory.

    Returns the resolved (symlink-free, absolute) file. Raises `ImportPathError` when the
    value is malformed, no repository root can be found (and none was given), the target lies
    outside the repository root, the resolved file does not itself have a glossary file name
    (a symlink to a file called something else), or no file exists there.
    """
    reason = check_import_syntax(value)
    if reason is not None:
        raise ImportPathError(INVALID, reason)
    base = glossary_path.resolve().parent
    target = (base / value.strip()).resolve()
    root = repo_root.resolve() if repo_root is not None else scope.find_repo_root(base)
    if root is None:
        raise ImportPathError(
            OUTSIDE_REPO,
            f"no repository root (a directory containing `.git`) found above {glossary_path}; "
            "pass --repo-root to name it",
        )
    if not target.is_relative_to(root):
        raise ImportPathError(
            OUTSIDE_REPO, f"`imports: {value.strip()}` resolves outside the repository root {root} ({target})"
        )
    if not is_glossary_name(target.name):
        raise ImportPathError(
            INVALID,
            f"`imports: {value.strip()}` resolves to {target}, which is not a file called {_NAME_RULE}",
        )
    if not target.is_file():
        raise ImportPathError(MISSING, f"`imports: {value.strip()}` names {target}, which is not a file")
    try:
        stored = os.listdir(target.parent)
    except OSError:
        stored = [target.name]  # the directory cannot be listed; the read reports any problem
    if target.name not in stored:  # a case-insensitive filesystem matched e.g. GLOSSARY.MD
        raise ImportPathError(
            INVALID,
            f"`imports: {value.strip()}` names {target}, which is stored under another spelling of `{target.name}`",
        )
    return target


def _identity(real: Path) -> tuple[int, int] | Path:
    """What makes two paths the same glossary: the file's device and inode, so a path that
    differs only by letter case on a case-insensitive filesystem is the same file. A path
    that cannot be stat'ed (an entry held only as text) is identified by the path itself."""
    try:
        st = os.stat(real)
    except OSError:
        return real
    return (st.st_dev, st.st_ino)


def _display(importer: Node, value: str, real: Path, relative: bool) -> Path:
    """The path to show for an imported glossary: the importer's display directory joined with
    the declared value. When that lexical path does not lead to the resolved file (a symlinked
    directory followed by `..`), the resolved file itself, relative to the working directory
    when the entry was given as a relative path."""
    lexical = Path(os.path.normpath(importer.path.parent / value))
    if lexical.resolve() == real:
        return lexical
    if relative:
        try:
            return Path(os.path.relpath(real))
        except ValueError:  # no relative path exists (another drive)
            return real
    return real


def load(entry_path: Path, *, text: str | None = None, repo_root: Path | None = None) -> ImportGraph:
    """Load the import graph rooted at `entry_path`.

    `text` supplies the entry's content when the caller already holds it; otherwise the entry
    is read (a read failure propagates). Every problem below the entry is recorded on the edge
    that declared it, so one run reports them all. The walk is depth-first in declaration
    order and iterative, so the depth of an import chain is not bounded by the call stack.
    """
    if text is None:
        text = entry_path.read_text(encoding="utf-8", newline="")
    entry = Node(path=entry_path, real=entry_path.resolve(), text=text, model=model.parse(text))
    relative = not entry_path.is_absolute()
    nodes: dict[tuple[int, int] | Path, Node] = {_identity(entry.real): entry}
    order: list[Node] = [entry]
    # The glossaries being loaded, outermost first, each with its declarations still to follow.
    stack: list[tuple[Node, Iterator[ImportDecl]]] = [(entry, iter(declared_imports(entry.model)))]

    while stack:
        node, pending = stack[-1]
        decl = next(pending, None)
        if decl is None:
            stack.pop()
            continue
        edge = Edge(decl.line, decl.value)
        node.edges.append(edge)
        try:
            # Resolved from the importer's real location: its display path may run through a symlink.
            real = resolve_import(node.real, decl.value, repo_root)
        except ImportPathError as exc:
            edge.code, edge.error = exc.code, str(exc)
            continue
        key = _identity(real)
        known = nodes.get(key)
        if known is not None:
            edge.target = known
            if node.path not in known.imported_by:
                known.imported_by.append(node.path)
            depth = next((i for i, (loading, _) in enumerate(stack) if loading is known), None)
            if depth is not None:  # `known` is still being loaded: this import closes a cycle
                chain = [str(loading.path) for loading, _ in stack[depth:]] + [str(known.path)]
                edge.code = CYCLE
                edge.error = f"`imports: {decl.value}` closes an import cycle: " + " → ".join(chain)
            continue
        display = _display(node, decl.value, real, relative)
        try:
            child_text = real.read_text(encoding="utf-8", newline="")
        except (OSError, UnicodeDecodeError) as exc:
            edge.code, edge.error = UNREADABLE, f"`imports: {decl.value}`: cannot read {display}: {exc}"
            continue
        child_model = model.parse(child_text)
        if child_model.frontmatter.get("id") != "glossary":
            edge.code = NOT_A_GLOSSARY
            edge.error = f"`imports: {decl.value}` names {display}, whose front matter does not declare `id: glossary`"
            continue
        child = Node(path=display, real=real, text=child_text, model=child_model, imported_by=[node.path])
        nodes[key] = child
        order.append(child)
        edge.target = child
        stack.append((child, iter(declared_imports(child.model))))

    return ImportGraph(entry=entry, nodes=order)
