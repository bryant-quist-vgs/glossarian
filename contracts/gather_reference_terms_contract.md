Contract version: v4

# gather_reference_terms — Inbound glossary-link resolver: Contract

Scan a documentation tree (default `docs/`) for inbound `glossary.md#<slug>` fragment
links, deduplicate the referenced slugs, build the set of anchors the glossary actually
exposes (the `github_slug` of every heading in `docs/glossary.md`, via the shared
`glossarian.model`), and **fail when a referenced slug resolves to no heading**. It is the
link-integrity half of the glossary-anchor repair — the complement of
`glossary_format_check` (which validates the glossary's own shape). It reports resolved and
unresolved references (as a text report or JSON) and sets an exit code; its only optional
write is a JSON report file — it never edits any documentation or glossary file.

## Inputs

- **Argv positional `docs_root`** — zero or one path; defaults to `docs/`. The directory
  tree scanned recursively for inbound glossary links. **Trust:** operator-provided. A
  missing/unreadable directory is exit 2.
- **`--glossary PATH`** — optional (v3: no default). A **filter**: only references whose
  resolved path is this file are reported; references to other glossaries are skipped.
  **Trust:** operator-provided. A missing/unreadable PATH is exit 2.
- **`--repo-root DIR`** — optional (v3). The repository root a `governs` scope may not
  escape; default is the nearest `.git` above each glossary (see `scope` contract). v4: it
  is also the root every import must stay inside, the root a `<name>_glossary.md` link and
  a symlinked link target must stay inside (default: the nearest `.git` above the linking
  file), and the root the behavior-4b walk covers. A missing DIR is exit 2.
- **`--quiet`** — suppress all stdout/stderr reporting; rely on the exit code. Overrides every
  other reporting flag (a `--json FILE` artifact is still written — see Outputs).
- **`--failures`** — *scope:* narrow the term listing to the failing (unresolved) terms only;
  the resolved-term listing is omitted (header and summary footer still print).
- **`--terms-only`** — *detail:* list only the term names, with no per-reference lines (for an
  agent linting its own work, when it already knows the definitions). Mutually exclusive with
  `--verbose`.
- **`--verbose [N]`** — *detail:* under each `file:line` reference, quote the surrounding
  source — `N` lines before and after the line(s) containing the reference, clamped at the
  file's first/last line, shown with 1-based line numbers inside a framed block. `N` is an
  optional non-negative integer **defaulting to 3**; `--verbose 0` quotes only the line(s)
  holding the reference, `--verbose 1` adds one line on each side. Mutually exclusive with
  `--terms-only`.
- **`--debug`** — emit debug trace lines to **stderr** (orthogonal to the reporting flags and
  to `--json`).
- **`-h` / `--help`** — print the usage text to stdout and exit 0 before any parsing,
  validation, or read (v2). Takes precedence over every other argument.
- **`--json [FILE]`** — emit the findings as JSON. Without an argument: pretty-printed JSON to
  stdout (in place of the text report). With an argument: a filesystem path that **must be in
  a writable directory and must not already exist** — the JSON is written there, **never
  overwriting**. **Trust:** operator-provided; a pre-existing path, or an unwritable/absent
  parent directory, is exit 2.
  > Reporting controls are two orthogonal dimensions: **scope** (`--failures` = unresolved
  > terms only; default = both resolved and unresolved) and **detail** (`--terms-only` = names
  > only · *default* = names + `file:line` references · `--verbose [N]` = references + `N`
  > lines of surrounding source). `--terms-only` and `--verbose` are the two ends of the
  > detail axis and are **mutually exclusive**; the dimensions otherwise compose
  > (`--failures --verbose 3`). `--quiet` overrides all of them. `--debug` and `--json`
  > compose with any combination.
- **The scanned `.md` files and the glossary file** — UTF-8 markdown. **Trust:** repository
  content, trusted-at-rest; read and parsed as text, never executed.

(No stdin. No environment inputs.)

## Outputs

Two sinks: a **human-readable text report** (stdout; errors and `--debug` traces to stderr)
and an optional **JSON findings document**. The exit code is the load-bearing signal; the
reports are for humans and downstream tooling. All output is deterministic (sorted).

### Human-readable text report

Emitted by default; **absent under `--quiet`**, and replaced by JSON under `--json` with no
FILE. Structure:

- **Header** — two lines: the directory being scanned and the path to the targeted glossary:

  ```
  Scanning: docs/
  Glossary: docs/glossary.md
  ```

- **Body** — two orthogonal dimensions:
  - *scope* — **default** lists each **resolved** and each **unresolved** term (grouped,
    sorted); **`--failures`** lists only the unresolved terms.
  - *detail* — **`--terms-only`** prints just the term names; **default** prints each term
    followed by its sorted referencing `file:line` lines; **`--verbose [N]`** prints, beneath
    each `file:line` reference, the surrounding source lines (`N` before/after, clamped at the
    file boundaries) quoted with their line numbers inside a framed block, with a blank line
    between references.
  - the dimensions compose (`--failures --verbose 3` = unresolved terms with 3 lines of
    context per reference); `--terms-only` and `--verbose` cannot be combined.
- **Footer** — a summary line with the count of files scanned and the **number** of resolved
  and unresolved terms, followed by a final line of exactly `OK` (no unresolved) or `FAILED`
  (one or more unresolved).
- **Exit reason** — outside `--quiet`, every non-zero exit states why: the `FAILED` footer
  (exit 1) names the unresolved count; a path or `--json`-target failure (exit 2) prints the
  offending path and the failure mode to stderr.

Worked examples (two failing terms):

```
# --failures --terms-only          # --failures
Scanning: docs/                     Scanning: docs/
Glossary: docs/glossary.md          Glossary: docs/glossary.md

Unresolved (2):                     Unresolved (2):
  requirements-items-llm              requirements-items-llm
  human-holds                           docs/design.md:412
                                        docs/design.md:588
Files scanned: 11 | Terms ...           docs/state-tree.md:77
  resolved: 47 | unresolved: 2        human-holds
FAILED                                  docs/config.md:23

                                    Files scanned: 11 | Terms ...
                                      resolved: 47 | unresolved: 2
                                    FAILED
```

```
# --failures --verbose   (N defaults to 3; framed block per reference, line-numbered)
Scanning: docs/
Glossary: docs/glossary.md

Unresolved (2):
  requirements-items-llm
    docs/design.md:412
    --------------------------
    <source lines 409-415, with line numbers>
    --------------------------

    docs/design.md:588
    --------------------------
    <source lines 585-591, with line numbers>
    --------------------------

    docs/state-tree.md:77
    --------------------------
    <source lines 74-80, with line numbers>
    --------------------------

  human-holds
    docs/config.md:23
    --------------------------
    <source lines 20-26, with line numbers>
    --------------------------

Files scanned: 11 | Terms resolved: 47 | Terms unresolved: 2
FAILED
```

### JSON findings (`--json`)

- **No argument:** the complete findings as pretty-printed JSON on **stdout**, replacing the
  text report. Verbosity flags do not shape the JSON — it always carries the full findings.
- **`FILE` argument:** the same JSON written to `FILE`; stdout still carries the text report
  (header + footer per verbosity) unless `--quiet`.
- **Shape** (independent of the `--failures`/`--terms-only`/`--verbose` flags — the JSON
  always carries the complete findings):
  - `docs_root` — the path scanned; `glossary` — the `--glossary` filter or `null` (v3).
  - `glossaries` (v3) — a sorted map `path -> { exists, is_glossary, anchor_count, governs,
    scope, error, imports }` for every glossary some reference named; `imports` (v4) is the
    list of display paths of the glossaries it imports, directly or transitively.
  - `files_scanned` — count; `files` — the sorted list of scanned (non-archived) files.
  - `terms` — a sorted map `"<glossary>#<slug>" -> { glossary, slug, resolved: bool, status,
    reference_count: int, references: [{ file, line, status, hint }] }` (v3 keys and fields;
    `hint` (v4) is `null` or the behavior-4c string).
  - `summary` — `{ files_scanned, glossaries, terms_total, resolved, unresolved,
    references_by_status: {status: count}, result: "OK"|"FAILED" }`.
  `Load-bearing: this shape is the machine contract for any JSON consumer (the checklist's
  evidence capture at 2.4/5.1, CI). It does NOT embed the --verbose source-context lines
  (a text-report-only aid). Field renames or removals are load-bearing changes.`

### Exit codes

`0` every referenced slug resolves · `1` read OK but one or more referenced slugs resolve to
no glossary heading · `2` `docs_root`/`--glossary` path missing/unreadable/undecodable, a
`--json FILE` that already exists or whose parent directory is not writable, or a usage error
(`--verbose` with `--terms-only`, or an invalid `--verbose N`).
`Load-bearing: callers (the tests, and the checklist's run/validation steps 2.4 and 5.1) gate
on the exit code, not the prose. Exit 0 == "every inbound glossary.md#slug link in the
non-archived docs lands on a real heading anchor."`

### File output

At most the single `--json FILE` artifact, and only when that path does not already exist.
Never writes, creates, or edits any documentation or glossary file (that repair is the
migration's job — tasks `3.x`/`4.1`).

## Behaviors

Anything not listed here is undeclared drift.

1. **Discover the scan set.** Recurse `docs_root` for `*.md` files. For each, read its front
   matter via `glossarian.model.parse(text).frontmatter` and **skip any file whose front
   matter has `archived: true`.** Process the remaining files in a deterministic (sorted)
   order.
   `Load-bearing: exclusion keys off the durable, machine-checkable front-matter flag, NOT a
   hand-maintained path list (task 1.1 §2) — so it generalizes as more docs are archived,
   matching the repo's "retire = archive in place" pattern. The lone archived doc today is
   docs/orchestrator-design-notes.md.`

2. **Extract inbound glossary references.** In each scanned file, find every link target
   whose path component's basename is a glossary file name immediately followed by
   `#<fragment>`, capturing the path prefix, the file name, the fragment, and its 1-based
   source line. A glossary file name is `glossary.md` or (v4) `<name>_glossary.md`, `<name>`
   starting with a letter or digit and continuing with letters, digits, `_`, `.`, `-`; the
   link pattern is built from `glossarian.imports.GLOSSARY_NAME_PATTERN`, the expression
   behind `imports.is_glossary_name`, so a name an import accepts is a name a link can
   express. The name starts where its run of name characters starts, so in
   `[r]:pay_glossary.md#x` the file name is `pay_glossary.md`, and `{name}_glossary.md#x`
   holds no reference. Accept the bare form
   (`glossary.md#slug`, `payments_glossary.md#slug`) and any path-prefixed form (`./`,
   `../`, `sub/`, …). `myglossary.md#slug` and `my-glossary.md#slug` are not references.
   The fragment is captured up to the first link-terminating character; a NUL character
   ends a path and a fragment (v4), so no path holding one reaches the filesystem. **Resolve the path relative to the
   linking file's directory (v3)** — `os.path.normpath(file.parent / prefix / name)`
   — so the reference names one concrete glossary file; a `docs/glossary.md#…` link written
   inside `docs/diagrams/` names `docs/diagrams/docs/glossary.md`, exactly as GitHub would.
   Deduplicate into a map of `(glossary, slug) -> sorted set of "file:line"` references.
   `Load-bearing: fixtures cover direct links, relative links, duplicate references,
   underscore slugs, hyphenated slugs, and (v3) the subdir-prefixed form now being missing.`

2b. **When a `<name>_glossary.md` link is a reference (v4).** A link whose file name is
   `glossary.md` is always a reference. A link whose file name is `<name>_glossary.md` is a
   reference only when all of these hold, checked in this order:
   1. its path prefix does not contain `://` (a URL names nothing in this tree), and the
      link starts a path: it stands at the start of the line, or directly after whitespace,
      after a character that cannot be part of a link other than `#` (`(`, `)`, `<`, `>`,
      `[`, `]`, a quote, a backtick), or after one of `:` `=` `*` `|`. After anything else
      (`%`, `+`, `#`, ...) the match is the tail of a longer path or URL
      (`a%20b_glossary.md`, `page#sec/api_glossary.md`);
   2. the linking file has a repository root (`--repo-root`, else the nearest `.git` above
      the linking file) and the link's resolved path lies inside it. The directories of the
      path are percent-decoded first (`my%20dir/` is `my dir/`; the file name and the
      fragment are not decoded); a path whose directories, as written or once decoded, hold a
      character that is not printable (`str.isprintable`: control characters, C1 controls,
      format characters such as the bidirectional overrides, line and paragraph separators)
      is not a reference, and its trace line shows the link escaped. A path that leaves the root by `..`,
      by a symlinked directory, or by a symlink is not opened, not listed, and not tested
      for existence (resolving it makes the `lstat` calls of `Path.resolve()` on its
      components). A directory reached through a symlink is listed for the stored spelling
      (item 3) only when it lies inside the repository that holds the symlink;
   3. either the path names no file, which makes the reference `missing-glossary` (a file
      stored under another letter case than the link is written in counts as no file; decided
      by whether `os.listdir` of its directory holds the link's file name exactly), or the
      file is a glossary that declares its scope: it can be read as UTF-8, its front matter
      has `id: glossary`, its `## Governance` field block has a `governs` key, and behavior 4
      opens it.
   A link that is not a reference gets no status and is not counted; under `--debug` one
   trace line starting `not a reference:` says why. A file is listed among the glossaries
   only when some reference names it, so a file that only such links name is not listed.
   The decision is made per link, from the link's own file name and written path: when one
   file is reached both by a `glossary.md` link and by a `<name>_glossary.md` link (a
   symlink), each link is treated by its own rule, whatever order the links come in
   (behavior 3).
   `Load-bearing: a tree that holds a document called e.g. vgs_glossary.md which is not a
   glossarian glossary of the current format (no id: glossary, or no governs), and links
   into its headings, keeps passing; so does a link to a glossary on the web or in another
   repository. A mistyped path to an imported glossary (glossary/paymets_glossary.md#pan) is
   still reported.`
   `Load-bearing: no file outside the linking file's repository root is opened because a
   <name>_glossary.md link named it.`

3. **Load each linked glossary once (v3).** For every distinct glossary path as written
   (normalized against the linking file's directory), together with the first symlink
   that path descends through (behavior 4; v4: before, per resolved path, which let the
   first link to a file decide for a later link written differently): if the
   file is missing, record `exists: false`; otherwise parse it with `glossarian.model.parse`;
   if its front matter lacks `id: glossary`, record `error` (not a glossary); else compute
   the anchor set — `glossarian.github_slug(heading_text)` for **every ATX heading in the
   model's fence-aware body, at every level** (term `###` headings, `# Glossary`,
   `## Governance`, …) — and resolve its scope with `glossarian.scope.resolve_scope(path,
   governs, repo_root)`, recording the scope or the `ScopeError` reason (an absent `governs`
   is recorded as an error too). A `glossary.md` link whose file cannot be read or decoded ends
   the run (behavior 8, exit `2`); for a `<name>_glossary.md` link see behavior 2b.
   Written paths whose file was opened and that resolve (`Path.resolve()`) to the same path
   are one glossary in the report, listed under the first referenced path that reached it
   (as in v3; two spellings that only a case-insensitive filesystem equates, and two hard
   links, stay two). A written path whose file was not opened (no file, another spelling, a
   refused symlink) is listed under itself. Every reference's status is its own link's.
   `Load-bearing: the slug is the shared github_slug (one definition, no drift) so a slug in
   this set equals GitHub's real anchor; underscores are preserved (human_holds, managed_by),
   spaces become hyphens, and the General/Supplemental Punctuation blocks are stripped — all
   delegated to github_slug, never re-implemented here.`

4. **Give each reference a status (v3).** In order: `missing-glossary` (no file at the
   resolved path), `not-a-glossary` (a `glossary.md` link only, behavior 2b: no
   `id: glossary`; or, v4, the link's path descends through a symlink, as its last component
   or as a directory, to a file that has no glossary file name or that lies outside the
   repository that holds the symlink (`--repo-root` when given, else the nearest `.git`
   above the symlink; when the path descends through several symlinks, the first one, the
   one nearest the linking file, so a second symlink further on cannot widen what the first
   may lead to), which is
   not opened and whose imports are not loaded; with no such repository root only the name
   is checked. Only the components below the directory where the link stops climbing with
   `..` count: a symlink above the linking file, such as a checkout reached through a
   symlinked directory, is not one the link descends through), `invalid-scope` (no or unsafe
   `governs`; the glossary's `error` says why), `out-of-scope` (the linking file is not
   inside the glossary's resolved scope — `scope.governs_path` — and, v4, no glossary
   governing it imports the target: behavior 4b), `unresolved-anchor` (the
   fragment is not in the anchor set; literal comparison, anchors already lowercased by
   `github_slug`), else `resolved`. A term finding is *resolved* iff **every** reference to
   it is; its `status` is the first non-resolved reference's. Collect **all** failures —
   never fail-fast.
   `Load-bearing: out-of-scope is what makes "the item linking to the glossary is indeed
   governed by that glossary" machine-checked; a doc under kb/ linking ../docs/glossary.md
   when that glossary governs only docs/ fails CI.`
   `Load-bearing: this is GitHub-fidelity resolution, so a fragment an author wrote that
   github_slug would not emit for any heading (e.g. the inbound requirements-items-llm vs the
   heading slug requirements→items-llm, or any link into the pre-migration bold-paragraph
   glossary) is correctly reported as unresolved — that failing output is the evidence task
   2.4 preserves before the migration.`

4b. **Imports extend who may link (v4).** A linking file that is not inside the target
   glossary's own scope is still in scope when some glossary **that governs the linking
   file imports the target**, directly or transitively (`glossarian.imports`). To find such
   a glossary the resolver looks, once per repository root and only when a reference would
   otherwise be `out-of-scope`, at every file with a glossary file name (`glossary.md` or
   `<name>_glossary.md`), in sorted order within a directory, under the linking file's
   repository root (`--repo-root`, else the nearest `.git` above the linking file),
   skipping directories whose name starts with `.`; each one that declares `id: glossary`,
   has a valid `governs` scope, and imports at least one glossary is a candidate. With no
   repository root there is no candidate and the reference stays `out-of-scope`. The target
   glossary's own `governs` must still be valid (`invalid-scope` is decided first).
   Only the importing glossary that governs the linking file needs a `governs` scope: a
   glossary between it and the target on the import path conveys the right whatever its own
   `governs` says. The walk never follows a directory symlink, and a file that is a symlink
   to a file outside the repository root, or to a file with no glossary file name, is not
   opened; a file that cannot be read or decoded is passed over. The walk covers
   the whole repository root, vendored trees included, so `--repo-root` names the
   repository and nothing wider (see Assumptions).
   `Load-bearing: a shared glossary can declare governs: . and stay portable; the project's
   entry glossary, which governs the project's documents, is what lets them link to it.`
4c. **Moved-term hint (v4).** When a reference is `unresolved-anchor` and its slug is the
   slug of a term entry (any heading the model parses as an entry under `## Definitions`) of
   a glossary the target imports (directly or transitively), the reference
   carries `hint: "defined in <path>"`, the path being that glossary's display path. The
   status is unchanged: the link is still broken on GitHub and still fails.
   `Load-bearing: after a term moves out of the entry glossary into an import, one gather
   run lists every stale link with the file to repoint it to.`
5. **Validate flags and the output target up front.** `-h`/`--help` anywhere in argv
   short-circuits first: usage to stdout, exit `0`, nothing read (v2;
   `Load-bearing: glossarian_install.sh --check runs glossarian-gather --help and expects
   exit 0`). Otherwise reject `--verbose` together with
   `--terms-only`, and a negative/non-integer `--verbose N`, as usage errors (exit 2). When
   `--json FILE` is given, confirm the parent directory is writable and `FILE` does **not**
   already exist **before scanning**, so a bad target fails fast (exit 2) without doing or
   partially emitting work.
   `Load-bearing: the no-overwrite guarantee is checked here; task 2.3 tests that a
   pre-existing --json target exits 2 and is never clobbered.`

6. **Render the report.** Emit the text report on stdout per the **scope** (`--failures` vs
   both) and **detail** (`--terms-only` / default `file:line` / `--verbose [N]`) selections —
   header (the scan root, then one line per linked glossary: `path — governs REL (N anchors)`,
   with `; imports K glossar(y|ies)` inside the parentheses when it imports any, v4), body
   (an unresolved reference's tag is `[status]`, or `[status; hint]` when it has a hint, v4),
   footer (file count, resolved/unresolved term counts, `OK`/`FAILED`)
   — OR, under `--json` with no FILE, the JSON findings on stdout instead. Nothing prints under
   `--quiet`. Under `--verbose [N]`, each reference is annotated with the source lines from `N`
   before to `N` after the line(s) holding the reference, **clamped** to the file's first/last
   line, quoted with 1-based line numbers inside a framed block; `N` defaults to 3, and
   `--verbose 0` quotes only the reference's own line(s). The findings themselves are built
   from the same resolved/unresolved term maps regardless of mode.
   `Load-bearing: task 2.3 covers the context-window math — N=0, N=1, the default N=3, clamping
   at the file's start and end, and a reference spanning two physical lines.`

7. **Write the JSON artifact when `--json FILE` is given.** Write the findings JSON to the
   pre-validated `FILE` (the sole filesystem write); the text report still goes to stdout
   unless `--quiet`. The file is created, never overwritten.

8. **Set the exit code, with a reason.** Exit `1` if any referenced slug is unresolved, else
   `0`; a read/decode failure of `docs_root` or the glossary, a bad `--json` target, or a
   usage error (`--verbose` with `--terms-only`, or an invalid `--verbose N`) short-circuits
   to exit `2`. Outside `--quiet`, a non-zero exit always prints its reason (the `FAILED`
   footer for exit 1; the offending path/flag and failure mode to stderr for exit 2).

9. **Debug tracing.** Under `--debug`, emit trace lines (files visited, references found,
   resolution decisions) to **stderr**, so stdout and any JSON stay clean. Off by default.

## Declared capability surface

- **Filesystem reads:** the `*.md` files under `docs_root` (default `docs/`), every glossary
  file a scanned link resolves to (v3 — these may lie outside `docs_root`, e.g.
  `../kb/glossary.md`; only files whose basename is `glossary.md` or, v4,
  `<name>_glossary.md` are ever opened; v4: a link that descends through a symlink, file or
  directory, is followed only to a file with such a name inside the repository that holds
  the symlink; a `<name>_glossary.md` link is followed only inside the linking file's
  repository root, with an `os.listdir` of the file's directory for its stored spelling and
  an `lstat` of each component its path descends through. Three ways a `glossary.md` link
  still reads a file outside the linking file's repository root, all as in v3: a link
  written with `..` and no symlink on the way, a link written as an absolute path, and a
  symlinked path when no repository root holds the symlink), every
  glossary those import (v4, read by `glossarian.imports`, inside the repository root of
  the glossary that declares the import, `--repo-root` when given), and
  (v4, behavior 4b, only when a reference would otherwise be out of scope) a directory walk
  of the linking file's repository root that skips dot-directories and opens only files
  named `glossary.md` or `<name>_glossary.md`; plus the
  `is_dir`/`.git`-existence probes of `glossarian.scope`. The `--verbose` source context is
  sliced from the file contents already read for reference extraction — no re-read or read
  elsewhere.
- **Filesystem writes:** at most the single `--json FILE` target, and only when it does
  **not** already exist (no overwrite/truncation) and its parent directory is writable. No
  writes when `--json FILE` is absent. In particular, no documentation or glossary file is
  ever modified.
- **Network access:** None.
- **Subprocess invocation:** None.
- **Environment variables read:** None.
- **Secrets handled:** None.
- **Privilege escalation:** None.

A reviewer should find directory traversal under `docs_root`, the behavior-4b `os.walk` of the
repository root, `path.read_text(...)` reads, a **single guarded write** to the
existence-checked `--json FILE` path (and `stderr` for `--debug`/errors), and nothing else
with side effects. The non-stdlib imports are `glossarian.model` and `glossarian.github_slug`
(pure, no I/O), `glossarian.scope` (path resolution and `.git`/`is_dir` probes), and
`glossarian.imports` (reads the glossaries a glossary imports); the front-matter read in
behavior 1 reuses `glossarian.model.parse` rather than a second front-matter parser.

## Assumptions for operation

- Python >= 3.14. Standard library only, plus `glossarian.model`, `glossarian.github_slug`,
  `glossarian.scope`, and `glossarian.imports`
  (package imports — no `sys.path` bootstrap; `glossarian` is an installed/workspace package).
- UTF-8 file I/O; run so the default `docs/` and `docs/glossary.md` resolve (repo root, or
  pass explicit paths).
- **`--repo-root` names the repository, nothing wider.** Behavior 4b walks every directory
  under it that does not start with `.`; pointed at a home directory it walks the home
  directory. Line numbers count lines as `sed` does (`glossarian.model.split_lines`).
  Every file is read without newline translation, so a lone `\r` is not a line break.
- **The tree is not changed while a run is in progress.** Each symlink check and the read
  that follows it are separate steps, as in `glossarian.imports`.
- **Letter case is checked for the file name of a `<name>_glossary.md` link only**
  (behavior 2b). On a case-insensitive filesystem a link to `glossary.md` still resolves to
  a file stored as `GLOSSARY.MD`, and a directory in a link's path may be written in another
  letter case; on GitHub such a link is broken.
- **Lines are of ordinary length.** On a line that holds the text `glossary.md#`, the link
  pattern takes time quadratic in the length of each run of characters without whitespace
  (a run of tens of thousands of characters takes seconds); a line without that text is not
  matched at all.
- **Import graphs are small.** Behavior 4b loads the import closure of each importing
  glossary separately; a chain of several hundred glossaries each importing the next takes
  tens of seconds.
- **A glossary is a file named `glossary.md` or `<name>_glossary.md`.** A reference names
  one by its path, resolved relative to the linking file; several glossaries may coexist,
  share a directory, and import one another.
- **A link to an existing `<name>_glossary.md` that is not a glossary with `governs` is not
  checked** (behavior 2b). A glossary of that name that has lost `id: glossary` or `governs`
  therefore stops having its links checked here; `glossarian-check` on it, or on the
  glossary that imports it, reports the loss (`import-not-a-glossary`, `governs-missing`).
- Front matter is the narrow `key: scalar` subset parsed by `glossarian.model`.
- The console-script wiring (an entry point alongside `glossarian-check` in
  `glossarian.cli`) is added when the script is implemented (`2.2`).

## Anti-patterns this script must not do

- Do **not** edit, rewrite, or "auto-fix" any doc or the glossary. The only write the script
  may perform is creating the explicit `--json FILE` report.
- Do **not** overwrite or truncate an existing file for `--json FILE`; a pre-existing target
  is exit 2, never a clobber. Do not write findings anywhere except that explicit path.
- Do **not** fail-fast; collect and report **all** unresolved slugs (behavior 4–5), so one
  run is a complete worklist for `4.1`.
- Do **not** re-implement the slug, the heading scan, or the front-matter parse — consume
  `glossarian.github_slug` and `glossarian.model`. Re-inlining is exactly the drift the
  package extraction removed (the F1/F2 trap, one level down).
- Do **not** import a YAML library.
- Do **not** resolve against a hand-maintained list of expected terms; the valid anchor set
  is derived from the **live** glossary's headings every run, so the tool tracks the glossary
  as it migrates.
- Do **not** treat an **unreferenced** glossary heading (a term no doc links to) as an error.
  The check is one-directional — inbound link → must hit a heading. Orphan-heading reporting
  is out of scope for this contract.

> **Flags for the migration plan (`1.3`/`3.x`) — surfaced, not silently resolved:**
> - **Anchor set = all headings, not Definitions terms only.** Chosen for GitHub fidelity (a
>   legitimate `glossary.md#governance` link should resolve). Task 1.1 found all 49 live
>   inbound slugs are term slugs, so in practice this only widens the valid set; if the
>   migration wants link targets restricted to `## Definitions` terms, this behavior (3) is
>   amended and the version bumped.
> - **Until `3.x` lands, this tool is expected to exit `1`** against the live docs: the
>   current glossary's terms are bold paragraphs, not headings, so almost no term link
>   resolves. That failing run is the `2.4` evidence, not a tool defect — symmetric to
>   `glossary_format_check` being expected to exit `1` on the pre-migration glossary.

## Revision rules

- Changing the anchor set (behavior 3 — all-headings vs Definitions-only), the accepted link
  forms (behavior 2), or the archived-exclusion key (behavior 1) is load-bearing: bump the
  version and re-check the migration plan and the `2.3` fixtures.
- Changing the JSON findings shape (field names/structure) or the set/semantics of the
  output flags (`--quiet`/`--failures`/`--terms-only`/`--verbose`/`--debug`/`--json`),
  including the `--verbose` context-window rules, is load-bearing: bump the version and
  re-check JSON consumers and the `2.3` fixtures.
- Slug or structural-parse changes live in `glossarian.github_slug` / `glossarian.model`'s
  contracts and ripple here; this script never owns them.
- Adding any capability to the declared surface (a write, a network call, a subprocess, an
  env read) requires operator review.
- The script's file header references the contract version it was built against; v0 became
  v1 once the `2.2` implementation and `2.3` tests passed against it. Subsequent changes
  that touch an input, output, load-bearing behavior, capability, or assumption bump to v2+.

## Change log

- **v4** — 2026-12-07: composable glossaries. Behavior 4 gains the import rule:
  a document may link to a glossary that a glossary governing the document imports, directly
  or transitively, so a linking file outside the target's own scope is `out-of-scope` only
  when no governing glossary imports the target (behavior 4b). An `unresolved-anchor`
  reference whose slug is a term of a glossary the target imports carries a `hint` naming
  that glossary (behavior 4c). The text header shows a glossary's import count, references
  print the hint, and the JSON gains `glossaries[*].imports` and `references[*].hint`. Reads
  extend to imported glossaries and, only when a reference would otherwise be out of scope,
  to the glossary files under the linking file's repository root.
  File names: a glossary file is `glossary.md` or `<name>_glossary.md`, so several can share
  a directory; `<name>_glossary.md#slug` links are references under the conditions of
  behavior 2b. A NUL character ends a link's path and fragment. A linked glossary reached
  through a symlinked directory is held to the rule for a symlinked file.
  Each written path to a glossary is loaded by its own rules, and a `<name>_glossary.md`
  link's directories are percent-decoded.
  Compatibility with v3: a tree in which no glossary declares `imports` and no link names a
  `<name>_glossary.md` produces the same statuses and exit code, with two exceptions. Lines
  are split at `\n` only (model contract v4, behavior 0), so a file that relies on a form
  feed, a vertical tab, U+0085, U+2028, U+2029, or a lone carriage return as a line break
  is read differently: a `###` heading after such a character is not a heading, and a file
  with carriage returns only is one line. And a link whose path descends through a symlink
  that leads out of the repository holding the symlink, or to a file with no glossary file
  name, is `not-a-glossary` instead of being opened. A `<name>_glossary.md#slug` link, which v3 did
  not look at, is now reported in two cases: its path, taken relative to the linking file,
  stays inside the repository and names no file there (`missing-glossary`; this includes
  such text inside a code span, and a web address written without `://`), or it names a file
  that declares `id: glossary` and `governs` and the link fails a later check
  (`invalid-scope`, `out-of-scope`, `unresolved-anchor`).
  Review: 2026-12-07, fresh subagents, three rounds, SAFE WITH CONDITIONS (`--repo-root`
  names the repository). Round 1, 2 MEDIUM: the 4b walk covers the whole repository root
  (declared as an assumption; a symlinked `glossary.md` leaving the root is skipped); test
  gaps for 4b (tests added). 3 LOW (hint wording, an intermediate import's `governs`, false
  capability notes): contract corrected. Round 2, 1 MEDIUM: a link target that is a symlink
  to another file or out of the repository was opened and its imports loaded; not opened
  now (behavior 4). 3 LOW: the walk's name rule was untested (test added), the walk read the
  unchecked path (fixed), 4b reloads each closure (accepted: import graphs are small).
  Round 3, 3 LOW: a plain glossary outside an explicit `--repo-root` had become
  `not-a-glossary` (restored to `invalid-scope`, test added); a link's letter case is not
  checked (accepted: unchanged from v3, declared); the unchanged-tree assumption was
  missing (added).
  Review of the file-name rule (`<name>_glossary.md`, added to this change before it was
  committed): 2026-12-07, fresh subagents, four more rounds, SAFE WITH CONDITIONS each time
  (`--repo-root` names the repository). Round 4, 2 HIGH: a `<name>_glossary.md` link opened
  files outside the repository (now followed only inside the linking file's repository
  root, behavior 2b); trees that passed could fail (a file of that name with no `governs`,
  a URL; behavior 2b now limits what is a reference, and the compatibility paragraph above
  states what remains). 3 MEDIUM: a NUL in a link raised (it ends the link now); one file
  reached by both kinds of name gave an order-dependent result (each written path is loaded
  by its own rules); the link pattern and `is_glossary_name` disagreed (one shared
  expression). Round 5, 3 MEDIUM: a symlinked directory out of the repository was followed
  for a `glossary.md` link, results still depended on order across nested repositories, and
  the compatibility sentence was false; all fixed. Round 6, 2 MEDIUM: the listing was keyed
  so that one linking file's result replaced another's, and a scan root given through a
  symlink made every link count as symlinked; the symlink rule now looks only at symlinks
  the link's own path descends through. Round 7, 3 MEDIUM: a second symlink at the far end
  undid the refusal of the first (the first symlink decides now), the non-printable
  character guard also dropped `glossary.md` links (named links only now), and surviving
  mutants (tests added). The round-7 fixes were not reviewed again; each has a test built
  from the reviewer's input. LOW flags across the rounds: resolved, except these accepted
  and declared in Assumptions: the pattern's quadratic cost on a long unbroken run, and a
  `glossary.md` link's letter case.
- v3 — path resolution, governed scope, multi-glossary report (2026-11-04): behaviors 2–4
  rewritten, `--glossary` becomes a filter, `--repo-root` added, text header lists every
  linked glossary (`path — governs REL (N anchors)` / `— missing` / `— <error>`), unresolved
  terms and their references carry `[status]` tags, JSON gains `glossaries`, per-reference
  `status`, `summary.glossaries`, `summary.references_by_status`, and `<glossary>#<slug>`
  term keys. Reads extend to linked glossaries outside `docs_root`.
- v2 — standalone-repo graduation: `-h`/`--help` prints usage and exits 0 (input; behavior
  5 short-circuit), so the PATH-shim installer's `--check` has a read-nothing invocation to
  run. No link-form, anchor-set, JSON-shape, or capability change. Test path now relative to
  the repo root.

### Earlier version notes

These notes stood at the top of the contract through v3.

> **v3 — path resolution and governed scope (2026-11-04).** A repository may hold several
> glossaries (a tooling glossary and a knowledge-base glossary side by side). Three changes:
> (1) each link's **path is resolved relative to the linking file**, as GitHub resolves it,
> to find the glossary it actually names — the v1/v2 "basename only" matching (which let
> `docs/glossary.md#x` from `docs/diagrams/` resolve) is gone, and such a link is now
> `missing-glossary`; (2) the linking file must lie inside the **scope that glossary governs**
> (`governs:` under `## Governance`, resolved by the shared `glossarian.scope`), else the
> reference is `out-of-scope`; (3) the report and JSON are keyed `<glossary>#<slug>`, carry a
> per-reference **status** (`resolved`, `missing-glossary`, `not-a-glossary`,
> `invalid-scope`, `out-of-scope`, `unresolved-anchor`), and describe every linked glossary.
> `--glossary PATH` is now a **filter** (report only references targeting that file) rather
> than the anchor source; `--repo-root DIR` bounds the scope when no `.git` is above the
> glossaries. Exit semantics are unchanged: `0` only when every reference fully resolves.
>
> **v1 — ratified.** The contract was authored ahead of the script (checklist task `2.1`,
> as v0); the script (`2.2`) and its tests (`2.3`,
> `tests/test_gather_reference_terms.py`, all passing) are now built
> against it, so v0 → v1. First run-against-live-docs is `2.4`. The
> tool is built **in the `glossarian` package**, not the gitignored `scripts/docs/`, because
> it must compute heading anchors with the *same* parser and slug Sedric's runtime glossary
> tool (`contracts.15`) will use — so "this inbound link resolves" is decided by the same
> machinery that decides "this term is parseable by Sedric." Single-sourced via
> `glossarian.model` + `glossarian.github_slug`; no second parser, no second slug.
>
> **Grounded in task `1.1`** (`.assessments/1.1.summary.md`): the in-scope referrers are the
> non-archived `docs/` set (152 links / 49 distinct slugs across 11 docs as of the fork —
> `design.md`, `glossary-tool.md`, the three `diagrams/` docs, `state-tree.md`, `config.md`,
> `lacey-parity.md`, `decisions.md`, and `interfaces/{tag-grammar,tool-catalog}.md`); the one
> archived doc (`orchestrator-design-notes.md`, front matter `archived: true`) is excluded.
> The two known mismatch classes 1.1 surfaced — the arrow in `requirements→items LLM` and the
> live glossary's bold-paragraph (non-heading) terms — are exactly what this tool is meant to
> report as unresolved until the `3.x` migration lands.
