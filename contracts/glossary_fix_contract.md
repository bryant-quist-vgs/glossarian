Contract version: v2

# glossary_fix — Trivial-issue repairer: Contract

`glossarian-fix GLOSSARY_PATH [--repo-root DIR] [--dry-run] [--quiet]` applies the repairs
that `glossary_format_check` marks as fixable (`Violation.fix`), re-validates, and reports
what changed and what still fails. It is the **only** glossarian tool that edits a glossary,
and it edits exactly one file, in place, atomically, only when a repair applies.

> **Division of labour.** The linter decides *what* is fixable and describes the change (so
> `glossarian-check` can print the hint and the command); this module performs it. Adding a
> repair means adding a `fix` description to the linter rule **and** an `apply` branch here.

## Inputs

- **Argv positional `GLOSSARY_PATH`** — exactly one. **Trust:** operator-provided.
- **`--repo-root DIR`** — passed to the check (bounds the `governs` scope and every import).
- **`--dry-run`** — plan and print; write nothing.
- **`--quiet`**, **`-h` / `--help`** — as for the other tools.
- **The glossary text** — UTF-8. **Trust:** repository content; parsed, never executed.

## Outputs

- **The rewritten glossary** at GLOSSARY_PATH (not under `--dry-run`, not when nothing is
  repairable): written to a temp file in the same directory, then `os.replace`d, so a crash
  leaves either the old or the new file, never a partial one, and no temp file.
- **stdout:** one line per repair (`PATH:LINE: <description>` or `PATH: <description>`,
  prefixed `would ` under `--dry-run`), sorted by line; a count line (`N repairs applied` /
  `… planned (dry run, nothing written)` / `nothing to repair`); one `still failing: …` line
  per remaining violation; `OK: PATH` when none remain.
- **Exit codes:** `0` valid after the run (the dry-run answer is "would be valid") · `1`
  violations remain · `2` path missing/unreadable/unwritable, bad usage.

## Behaviors

1. **The repair set** (each keyed by the linter's violation `code`):
   - `term-no-blank-before-heading` — insert one blank line before the reported heading.
   - `section-case` — rewrite the mis-cased required `##` heading to its canonical text.
   - `section-missing` — for `Confusable Pairs`, `Renames and deprecated terms`, `Reserved
     Targets` only (`SECTION_STUBS`): insert `## <name>` + placeholder body before the first
     later required section that is present, else at end of file. Governance and
     Definitions are never stubbed.
   - `field-see-unresolved` / `field-reserved-for-unresolved` — when the linter offered a
     slug (the value's `github_slug` resolves), rewrite the value in place.
   - the `is_source_of_truth` warning — insert `is_source_of_truth: true` after the `id:`
     line of a well-formed front matter (or correct an existing non-true value).
2. **Order preserves line numbers.** Per pass: line-anchored repairs bottom-up, then section
   insertions, then the front-matter insertion. `Load-bearing: a repair applied at a stale
   line number corrupts the file; the test suite pins a case where all three kinds coexist.`
3. **Bounded passes.** Up to 3 validate→repair passes (a repair may expose the next fixable
   issue); stops early when a pass changes nothing.
4. **Idempotent.** A second run on the output reports `nothing to repair`, exit 0, and the
   file is byte-identical.
5. **Leaves the rest.** Non-fixable violations are reported as `still failing` and the file
   content around them is untouched.
6. **One file per run (v2).** When GLOSSARY_PATH imports other glossaries, the check covers
   them, but only the violations of GLOSSARY_PATH itself (`Violation.path is None`) and its
   own warnings are ever repaired. A violation in an imported glossary is printed as
   `IMPORTED_PATH:LINE: still failing: …`, followed by ``(fixable: run `glossarian-fix
   IMPORTED_PATH`)`` when the linter marked it fixable, and keeps the exit code at `1`.
   `Load-bearing: "glossarian-fix edits exactly the file it is given" holds for composed
   glossaries; a shared glossary is never rewritten as a side effect of fixing its importer.`
7. **Line endings (v2).** The file is read without newline translation and split with
   `glossarian.model.split_lines`, the lines the check numbers. A file that needs no repair
   is not written. A repaired file is written with `\n` line endings whatever it had; every
   other character of every untouched line is kept.

## Declared capability surface

- **Filesystem reads:** GLOSSARY_PATH; through the check, every glossary it imports (files
  named `glossary.md` or `<name>_glossary.md` inside the repository root, read by
  `glossarian.imports`) and the
  `.git` search of `glossarian.scope`.
- **Filesystem writes:** one temp file in GLOSSARY_PATH's directory, renamed over
  GLOSSARY_PATH (not under `--dry-run`, not when nothing is repairable). No other file is
  written; an imported glossary is never written.
- **Network access:** No network access.
- **Subprocess invocation:** No subprocess invocation.
- **Environment variables read:** No environment variables read.
- **Secrets handled:** No secrets handled.
- **Privilege escalation:** No privilege escalation.

## Anti-patterns this script must not do

- Do **not** guess content: never stub Governance or Definitions, never invent a `governs`,
  never demote/promote heading levels, never reorder sections.
- Do **not** touch any file other than GLOSSARY_PATH.
- Do **not** write when `--dry-run` or when no repair applies.

## Revision rules

- Adding a repair means a `fix` description on the linter rule and an apply branch here, in
  one change, with a version bump.
- Adding a capability to the declared surface requires operator review.
- A version is ratified only after review; one change is one bump.

## Change log

- **v2** — 2026-12-07: composable glossaries. The linter now checks every
  glossary the given one imports. Repairs are still applied to GLOSSARY_PATH alone
  (behavior 6); a violation in an imported glossary is printed as `still failing` under that
  glossary's path, with the `glossarian-fix` command when it is fixable, and counts toward
  exit `1`. Reads extend to the imported glossaries through the check. The file is split into
  lines with `glossarian.model.split_lines` (at `\n` only), the same lines the check numbers,
  so a form feed or U+2028 inside a line is kept in place and no repair lands a line off.
  The file is read without newline translation. A file that needs no repair is not written;
  a repaired file is written with `\n` line endings whatever it had (a CRLF file becomes
  LF), as under v1, where it was not stated.
  Imported glossaries may be named `<name>_glossary.md` (the rule is `glossarian.imports`'s;
  the script is unchanged).
  Review: 2026-12-07, fresh subagents, three rounds, SAFE TO RUN. 3 LOW: `--repo-root` was
  described as bounding `governs` only (reworded); the CRLF-to-LF rewrite of a repaired file
  was undeclared (behavior 7); reverting the line splitter passed the suite (test added).
  Round 3: a valid CRLF file is left byte-identical and a repaired one passes the check.
- **v1** — 2026-11-04: created.
