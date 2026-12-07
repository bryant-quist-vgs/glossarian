Contract version: v1

# imports — Glossary import graph: Contract

`glossarian.imports` turns the `imports:` declarations in a glossary's `## Governance` field
block (model contract v4) into a loaded **import graph**: the entry glossary, every glossary
it imports directly or transitively, and one edge per declaration carrying either the
glossary it names or the reason it could not be followed. It enforces the safety rules every
consumer relies on: an import is a relative path to a file named `glossary.md` or
`<name>_glossary.md` **inside the repository root**, and **an import cycle is recorded,
never followed**.
`glossary_format_check` reports the edge errors and validates every glossary in the graph;
`gather_reference_terms` uses the graph to decide which documents may link to an imported
glossary; `glossary_search` lists and searches the terms of every glossary in it. One
loader, so "this import is valid", "this document may link there", and "this term is found
there" cannot drift apart.

## Inputs

- **`entry_path: Path`** — the entry glossary. **Trust:** operator/caller-provided.
- **`text: str | None`** — the entry glossary's text when the caller already holds it
  (`glossary_fix` validates text it has repaired in memory); `None` reads `entry_path`.
- **`repo_root: Path | None`** — an explicit ceiling for every import in the graph. When
  `None`, the nearest ancestor-or-self of the *importing* glossary's directory containing
  `.git` (`scope.find_repo_root`).
- **The `imports` values** — **Trust:** repository content, untrusted; each is
  string-checked before it touches the filesystem.
- **The imported glossary files** — UTF-8 markdown. **Trust:** repository content; read and
  parsed, never executed.

## Outputs

- `IMPORTS_KEY = "imports"` — the field name, so the linter and the loader agree.
- `GLOSSARY_NAME_PATTERN` — the regular expression of a glossary file name, as a string:
  exactly `glossary.md`, or `<name>_glossary.md` where `<name>` starts with a letter or
  digit and continues with letters, digits, `_`, `.`, `-` (Unicode letters and digits count).
  `card_data_glossary.md` is one; `_glossary.md`, `.x_glossary.md`, `card data_glossary.md`,
  and `a(b)_glossary.md` are not.
- `is_glossary_name(name) -> bool` — whether `name` matches that expression in full.
  Compared as written; the letter case of `_glossary.md` matters. Pure.
  `Load-bearing: gather_reference_terms builds its link pattern from GLOSSARY_NAME_PATTERN
  and uses is_glossary_name for the files its behavior-4b walk opens and the file a
  symlinked link may lead to, so "a glossary file name" has one definition, and every name
  an import accepts can be written in a link.`
- `declared_imports(model) -> list[ImportDecl]` — one `ImportDecl(line, value)` per declared
  path, in document order. Pure.
- `check_import_syntax(value) -> str | None` — a reason the raw value is malformed, else
  `None`. Pure; no filesystem.
- `resolve_import(glossary_path, value, repo_root=None) -> Path` — the resolved file, or
  raises **`ImportPathError`** carrying a stable `code` and a human-readable reason.
- `load(entry_path, *, text=None, repo_root=None) -> ImportGraph` — the graph:
  - `entry: Node` and `nodes: list[Node]` — the entry first, then every imported glossary
    exactly once, depth-first in declaration order.
  - `Node`: `path` (the display path: the entry as given; an import as
    `normpath(importer's display directory / value)` when that path leads to the resolved
    file, otherwise the resolved file itself, relative to the working directory when the
    entry was given as a relative path), `real` (resolved), `text`, `model`, `edges`,
    `imported_by` (display paths of its importers, in discovery order, each once; the
    importer whose import closes a cycle is included).
    `Load-bearing: glossary_search prints path as the file an agent opens or passes to sed,
    so path always leads to the file the node's text was read from.`
  - `Edge`: `line`, `value`, `target: Node | None`, `code: str | None`, `error: str | None`.
    A followed import has `code is None`. A failed one has `target is None` and one of
    `import-invalid`, `import-missing`, `import-outside-repo`, `import-unreadable`,
    `import-not-a-glossary`. An import that closes a cycle has `code == "import-cycle"`, the
    chain in `error`, and `target` set to the glossary already being loaded.
  - `closure(node) -> list[Node]` — every glossary `node` imports, directly or
    transitively, excluding `node`, each once, depth-first in declaration order. Only
    followed imports count (`code is None`): a failed edge and an edge that closes a cycle
    contribute nothing.
    `Load-bearing: glossary_format_check resolves see / reserved-for and checks duplicate
    terms against closure(); because a cycle-closing edge is excluded, an imported glossary
    never resolves a term from the glossary that imports it, cycle or not.`
  `Load-bearing: glossary_format_check v7 turns each edge code into a violation of the same
  code; gather_reference_terms v4 and glossary_search v1 read nodes and closure(). The node
  order (entry first, then declaration order) is the order every report lists glossaries in,
  and the order that decides which definition of a duplicated term is "first".`

## Behaviors

1. **Declarations.** Every `imports:` line of the Governance field block contributes its
   value split on commas; the key may be repeated. Each resulting path is one declaration
   carrying the line it was written on. An `imports:` line with no value contributes one
   empty declaration, so it is reported and never silently ignored.
2. **Syntax.** Reject an empty value, a home-relative value (`~…`), a URL (`://`), an
   absolute path (POSIX `/…` or a Windows drive prefix `X:`), a backslash separator, a NUL
   byte, and any path whose last component is not a glossary file name (`is_glossary_name`:
   `glossary.md` or `<name>_glossary.md`). Several glossaries may therefore share one
   directory (`glossary/payments_glossary.md`, `glossary/architecture_glossary.md`), and a
   value with no `/` names a file beside the importing glossary.
   `Load-bearing: this runs before any path is resolved, so a hostile value never reaches
   the filesystem, and only files with a glossary file name are ever opened.`
3. **Resolution.** `target = (importing glossary's resolved directory / value).resolve()`:
   the importing glossary's own symlinks are resolved first, so `..` in a value steps from
   the directory the importing file really lives in, never from the path it was reached by.
   `load` resolves every import from the importer's `real` path for the same reason. The
   repository root is `repo_root` when given, else the nearest `.git` above that resolved
   directory; no root, or a target outside it, is `import-outside-repo`. This check runs
   before every later check, so a path outside the repository is never probed for content.
   A target inside the root whose own name is not a glossary file name (the value named a
   symlink that points at a file called something else) is `import-invalid`. A target that is
   not an existing file is `import-missing`. A file the filesystem matched under another
   spelling (`GLOSSARY.MD` or `Payments_Glossary.md` on a case-insensitive filesystem;
   decided by whether `os.listdir` of its directory holds the resolved name exactly) is
   `import-invalid`; the spelling checked is the resolved file's, not that of a
   symlink leading to it. A `repo_root` spelled in another letter case than the
   filesystem stores is compared as written, so its imports are `import-outside-repo`.
   `Load-bearing: "no glossary imports from outside its repository", symlinks included, and
   only files that really have a glossary file name are opened: the same ceiling scope
   applies to governs.`
4. **Load.** A resolved target is read as UTF-8 with no newline translation (`newline=""`,
   so `model.split_lines` sees the file's own line endings; the entry is read the same way)
   and parsed with `glossarian.model.parse`;
   an unreadable or undecodable file is `import-unreadable`; a file whose front matter does
   not declare `id: glossary` is `import-not-a-glossary`. A glossary reached by several
   paths (a diamond, a symlink, a repeated declaration, a path differing only in letter
   case on a case-insensitive filesystem) is loaded once, and every edge to it shares the
   node. Two paths are the same glossary when `os.stat` reports the same device and inode;
   a path that cannot be stat'ed is identified by its resolved path.
5. **Cycles.** Loading is depth-first in declaration order and iterative, so the depth of
   an import chain is not bounded by the call stack. An import whose target is a glossary
   currently being loaded (an ancestor in the walk, or the importing glossary itself) is
   recorded as `import-cycle` with the error
   ``"`imports: <value>` closes an import cycle: a → b → a"`` (display paths, from the
   glossary being re-entered down to the importer and back), and is not followed again.
   An import of a glossary that finished loading earlier (a diamond) is not a cycle.
   `Load-bearing: load() terminates on every input; closure() never loops and never
   crosses a cycle-closing edge.`
6. **Entry.** The entry is read from `entry_path` unless `text` is given. A read failure of
   the entry itself raises `OSError`/`UnicodeDecodeError` to the caller, which owns the exit
   code. The loader does not require the entry to declare `id: glossary`; callers decide.
7. **Record-only.** The module records structure and errors. It prints nothing and judges
   nothing beyond the edge codes above; whether a term is defined twice across the graph is
   the linter's rule.

Anything not listed is undeclared drift.

## Declared capability surface

- **Filesystem reads:** the entry glossary at the path the caller gives, whatever its name
  (unless `text` is given), and every file an `imports` declaration resolves to inside the
  repository root, each with a glossary file name (`glossary.md` or `<name>_glossary.md`);
  `Path.resolve()`, `is_file()`, `os.stat` (file identity), `os.listdir` of an import's
  directory (the stored file name), `os.path.relpath` against the working directory
  (display paths), and the `.git` existence probes of
  `glossarian.scope` on the importing glossaries' ancestors.
- **Filesystem writes:** No filesystem writes.
- **Network access:** No network access.
- **Subprocess invocation:** No subprocess invocation.
- **Environment variables read:** No environment variables read.
- **Secrets handled:** No secrets handled.
- **Privilege escalation:** No privilege escalation.

## Assumptions for operation

- Python >= 3.14, standard library only (`os`, `re`, `pathlib`, `dataclasses`), plus
  `glossarian.model` and `glossarian.scope`.
- UTF-8 file I/O.
- A repository is identified by a `.git` entry; nested repositories bound to the nearest.
- **The tree is not changed while a run is in progress.** The containment check and the
  read are separate steps: a process that swaps a directory, or the file itself, for a
  symlink between them can make one read land outside the repository root or on a file with
  another name. Whoever can do that can already write
  inside the repository; the loader does not defend against it, and a caller that needs to
  must run on a tree nothing else is writing to.

## Anti-patterns this module must not do

- Do **not** follow an import outside the repository root, and do not treat a missing
  repository root as "unbounded"; fail closed.
- Do **not** open a file whose basename is not a glossary file name, before or after
  symlinks are resolved.
- Do **not** resolve an import against a display path; resolve it against the importer's
  real location.
- Do **not** recurse into a glossary already being loaded, and do not recurse at all: the
  walk and `closure()` are loops.
- Do **not** raise on a bad import; record it on the edge so every problem is reported in
  one run.

## Revision rules

- Changing the syntax rules, the repository ceiling, the node order, or an edge code is
  load-bearing: bump the version and re-check `glossary_format_check`,
  `gather_reference_terms`, and `glossary_search`.
- Adding a capability to the declared surface requires operator review.
- A version is ratified only after review; one change is one bump.

## Change log

- **v1** — 2026-12-07: initial version. Created for composable glossaries: a single entry
  `glossary.md` that imports other glossaries, shared between projects.
  Review: 2026-12-07, fresh subagents, three rounds, SAFE WITH CONDITIONS (the tree is not
  changed during a run). Round 1, 2 HIGH: an import was resolved from the importer's display
  path, and a symlink named `glossary.md` to another file was opened; both fixed (behavior
  3) with tests. 1 MEDIUM (no symlink tests, weak cycle assertion): tests added. 4 LOW
  (recursion depth, the same file loaded twice on a case-insensitive filesystem,
  `imported_by` missing the cycle-closing importer, `closure()` crossing a cycle edge): all
  fixed. Round 2, 2 MEDIUM: the check-then-read race is declared as an assumption and not
  defended against; file identity was untested, hard-link and letter-case tests added. 2
  LOW (probe order untested, a file stored as `GLOSSARY.MD` opened): test added, spelling
  check added. Round 3: every fix confirmed; 1 LOW accepted (a symlink entry stored under
  another letter case is followed, because the file opened is really named `glossary.md`).
  File-name rule (added to this change before it was committed): an import names
  `glossary.md` or `<name>_glossary.md`, one expression shared with the link checker.
  Reviewed 2026-12-07 by fresh subagents with the link checker (gather contract v4, rounds 4
  to 7). 1 MEDIUM: the first form of the rule accepted names a link cannot express (a
  space, parentheses); `<name>` is now limited to letters, digits, `_`, `.`, `-`. 2 LOW:
  the `os.listdir` fallback and the spelling check were untested off a case-insensitive
  filesystem (tests added); the capability surface said every file read has a glossary
  file name, which is untrue of the entry (corrected).
