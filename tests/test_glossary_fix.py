"""test_glossary_fix — tests for glossarian.glossary_fix, contract v2.

v2 coverage (appended at the end of the file): when the glossary imports others, only the
given file is repaired; an imported glossary is byte-identical afterwards, its violations
are printed as still failing under its own path with the fix command when fixable, and the
exit code stays 1 until they are resolved (behavior 6).

Coverage:
  - Each repair: blank line before a `###`, mis-cased section, missing placeholder section
    (inserted at its canonical position), `see:` and `reserved-for:` term→slug, missing
    `is_source_of_truth`.
  - Ordering: repairs apply to the line numbers the check reported even when an earlier
    insertion shifts the file (the front-matter line goes in last).
  - Idempotence: a second run changes nothing and reports "nothing to repair".
  - Non-fixable violations are left and reported as "still failing" (exit 1).
  - --dry-run prints the plan and writes nothing; the write is atomic and leaves no temp file.
  - Usage / path errors are exit 2.
"""

from __future__ import annotations

from pathlib import Path

from glossarian import glossary_fix as gfx
from glossarian import glossary_format_check as gfc

BROKEN = """\
---
id: glossary
---

# Glossary

## Governance

```glossary
governs: ../
```
Rules.

## Definitions

### working agent
```glossary
see: human holds
reserved-for: Lacey Tool
```
Body.
### human holds
Body two.

### Lacey Tool
```glossary
reserved-for-target: true
```
A tool.

## Confusable pairs

| a | b | c |
|---|---|---|

## Reserved Targets

| Target | What | Local | Remote |
|---|---|---|---|
| [Lacey Tool](glossary.md#lacey-tool) | tool | ~/lacey | github.com/x/lacey |
"""


def repo_glossary(tmp_path: Path, text: str = BROKEN) -> Path:
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    (tmp_path / "repo" / "docs").mkdir()
    p = tmp_path / "repo" / "docs" / "glossary.md"
    p.write_text(text, encoding="utf-8")
    return p


def test_fix_repairs_everything_fixable_and_is_green(tmp_path: Path, capsys) -> None:
    p = repo_glossary(tmp_path)
    assert gfc.main([str(p), "--quiet"]) == 1
    assert gfx.main([str(p)]) == 0
    out = capsys.readouterr().out
    assert "6 repairs applied" in out and out.rstrip().endswith(f"OK: {p}")
    text = p.read_text(encoding="utf-8")
    assert "is_source_of_truth: true" in text
    assert "see: human-holds" in text and "reserved-for: lacey-tool" in text
    assert "Body.\n\n### human holds" in text  # blank inserted before the heading, not elsewhere
    assert "```\nBody.\n" in text  # no stray blank between the fence and the body
    assert "## Confusable Pairs" in text
    assert "## Renames and deprecated terms\n\nNone yet.\n\n## Reserved Targets" in text  # canonical position
    assert gfc.main([str(p), "--quiet"]) == 0


def test_fix_is_idempotent(tmp_path: Path, capsys) -> None:
    p = repo_glossary(tmp_path)
    gfx.main([str(p), "--quiet"])
    after = p.read_text(encoding="utf-8")
    assert gfx.main([str(p)]) == 0
    assert "nothing to repair" in capsys.readouterr().out
    assert p.read_text(encoding="utf-8") == after


def test_dry_run_writes_nothing(tmp_path: Path, capsys) -> None:
    p = repo_glossary(tmp_path)
    assert gfx.main([str(p), "--dry-run"]) == 0  # would be valid after the planned repairs
    out = capsys.readouterr().out
    assert "would insert a blank line" in out and "6 repairs planned (dry run, nothing written)" in out
    assert p.read_text(encoding="utf-8") == BROKEN
    assert sorted(x.name for x in p.parent.iterdir()) == ["glossary.md"]  # no temp file left behind


def test_non_fixable_left_and_reported(tmp_path: Path, capsys) -> None:
    text = BROKEN.replace("### human holds", "### human (holds)")
    p = repo_glossary(tmp_path, text)
    assert gfx.main([str(p)]) == 1
    out = capsys.readouterr().out
    assert "still failing: term heading must contain only the canonical term" in out
    assert "### human (holds)" in p.read_text(encoding="utf-8")  # untouched


def test_nothing_to_repair_on_valid_file_exit_0(tmp_path: Path, capsys) -> None:
    p = repo_glossary(tmp_path)
    gfx.main([str(p), "--quiet"])
    assert gfx.main([str(p)]) == 0
    assert "nothing to repair" in capsys.readouterr().out


def test_only_the_glossary_is_written(tmp_path: Path) -> None:
    p = repo_glossary(tmp_path)
    before = sorted(str(x) for x in tmp_path.rglob("*"))
    gfx.main([str(p), "--quiet"])
    assert sorted(str(x) for x in tmp_path.rglob("*")) == before


def test_usage_and_path_errors(tmp_path: Path, capsys) -> None:
    assert gfx.main(["-h"]) == 0
    assert capsys.readouterr().out.startswith("Usage: glossarian-fix")
    assert gfx.main([]) == 2
    assert gfx.main([str(tmp_path / "nope.md")]) == 2
    assert gfx.main([str(tmp_path)]) == 2
    p = repo_glossary(tmp_path)
    assert gfx.main([str(p), "--bogus"]) == 2
    assert gfx.main([str(p), "--repo-root"]) == 2
    assert p.read_text(encoding="utf-8") == BROKEN


# --------------------------------------------------------------------------- #
# v2 — one file per run when the glossary imports others (behavior 6)          #
# --------------------------------------------------------------------------- #


def _importing_pair(tmp_path: Path) -> tuple[Path, Path]:
    """docs/glossary.md (fixable: no blank line before a heading) imports docs/shared/glossary.md
    (fixable: the same issue, plus a non-fixable empty body)."""
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    docs = tmp_path / "repo" / "docs"
    (docs / "shared").mkdir(parents=True)
    head = "---\nid: glossary\nis_source_of_truth: true\n---\n\n# Glossary\n\n## Governance\n\n```glossary\n"
    tail = (
        "\n## Confusable Pairs\n\nNone yet.\n\n## Renames and deprecated terms\n\nNone yet.\n\n"
        "## Reserved Targets\n\nNone.\n"
    )
    entry = docs / "glossary.md"
    entry.write_text(
        head
        + "governs: ../\nimports: shared/glossary.md\n```\n\n## Definitions\n\n"
        + "### alpha\nFirst.\n### beta\nSecond.\n"
        + tail,
        encoding="utf-8",
    )
    shared = docs / "shared" / "glossary.md"
    shared.write_text(
        head + "governs: .\n```\n\n## Definitions\n\n" + "### gamma\nThird.\n### delta\n" + tail, encoding="utf-8"
    )
    return entry, shared


def test_imported_glossary_is_never_edited(tmp_path: Path, capsys) -> None:
    # Load-bearing: glossarian-fix edits exactly the file it is given.
    entry, shared = _importing_pair(tmp_path)
    shared_before = shared.read_bytes()
    rc = gfx.main([str(entry)])
    out = capsys.readouterr().out
    assert rc == 1  # the imported glossary still fails
    assert shared.read_bytes() == shared_before
    assert "### alpha\nFirst.\n\n### beta" in entry.read_text(encoding="utf-8")  # the entry was repaired
    assert "1 repair applied" in out
    assert f"{shared}:" in out and "still failing" in out
    assert f"(fixable: run `glossarian-fix {shared}`)" in out  # the blank-line issue in the import
    assert "empty definition body" in out  # the non-fixable one, no fix hint on its line
    empty_line = next(ln for ln in out.splitlines() if "empty definition body" in ln)
    assert "fixable" not in empty_line


def test_fixing_the_import_then_the_entry_goes_green_except_the_unfixable(tmp_path: Path, capsys) -> None:
    entry, shared = _importing_pair(tmp_path)
    assert gfx.main([str(shared)]) == 1  # the empty body needs a human
    shared.write_text(
        shared.read_text(encoding="utf-8").replace("### delta\n", "### delta\nFourth.\n"), encoding="utf-8"
    )
    assert gfx.main([str(entry)]) == 0
    capsys.readouterr()
    assert gfx.main([str(entry)]) == 0
    assert "nothing to repair" in capsys.readouterr().out


# --------------------------------------------------------------------------- #
# Line splitting agrees with the check (behavior: repairs land on the line     #
# the check reported)                                                          #
# --------------------------------------------------------------------------- #


def test_repair_lands_on_the_reported_line_when_a_line_holds_unusual_break_characters(tmp_path: Path) -> None:
    odd = "Body with a form feed\x0cand a separator\u2028inside."
    text = BROKEN.replace("Rules.", odd)
    p = repo_glossary(tmp_path, text)
    assert gfx.main([str(p), "--quiet"]) == 0
    fixed = p.read_text(encoding="utf-8", newline="")
    assert odd + "\n" in fixed  # the line is kept byte for byte
    assert "Body.\n\n### human holds" in fixed  # and the blank line went where the check said
    assert gfc.main([str(p), "--quiet"]) == 0


def test_crlf_file_is_repaired_and_written_with_lf(tmp_path: Path) -> None:
    p = repo_glossary(tmp_path)
    p.write_bytes(BROKEN.replace("\n", "\r\n").encode())
    assert gfx.main([str(p), "--quiet"]) == 0
    raw = p.read_bytes()
    assert b"\r" not in raw and b"Body.\n\n### human holds" in raw
    assert gfc.main([str(p), "--quiet"]) == 0


def test_valid_crlf_file_is_left_untouched(tmp_path: Path) -> None:
    p = repo_glossary(tmp_path)
    gfx.main([str(p), "--quiet"])
    crlf = p.read_bytes().replace(b"\n", b"\r\n")
    p.write_bytes(crlf)
    assert gfx.main([str(p), "--quiet"]) == 0
    assert p.read_bytes() == crlf
