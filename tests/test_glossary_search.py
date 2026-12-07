"""test_glossary_search — tests for glossarian.glossary_search, contract v1.

Coverage (one or more tests per contract behavior / load-bearing annotation):
  - Happy path: no query lists every term of the entry glossary and of its imports, names
    only, grouped under each defining file with heading line numbers.
  - Outputs (load-bearing format): the group header (`entry glossary` / `imported by …`),
    the right-aligned `LINE: term` lines, `--short` definitions (`short:` field, else the
    first body line, cut at 160 characters), the `==> PATH:START-END #slug (…) <==` header
    and verbatim entry of `--full`, the `--glossaries` tree, and the closing lines.
  - Behavior 2 (tolerance, load-bearing): a missing import and an import cycle are warnings
    on stderr and the loaded glossaries are still searched.
  - Behavior 3 (match): case-insensitive name, slug form, alias (with the note), substring,
    whitespace-insensitive phrase, literal (not a pattern).
  - Behavior 4 (select, load-bearing): exact-first ordering, `--exact`, `--text`, and the
    text fallback with its notice when no name matches.
  - Behavior 5 (provenance, load-bearing): a term from a transitive import is shown under
    that import's path with the right line; `--full` line ranges slice the real file.
  - Behavior 6 (defaults): names without a query, definitions with one.
  - Behavior 7 (no match): exit 1 with closest names; alias suggestions name their term.
  - Behavior 8 (usage): unknown option, two detail levels, `--glossaries` with a query,
    `--exact` without a query, a missing option value, a missing glossary, a non-glossary.
  - Behavior 9 (help, load-bearing for the installer's --check): exit 0, reads nothing.
  - Capability boundary: nothing is written.

Run with:  uv run pytest tests/test_glossary_search.py
"""

from __future__ import annotations

from pathlib import Path

import pytest

from glossarian import glossary_search as gs
from glossarian import model


def glossary(definitions: str, *import_lines: str, governs: str = ".") -> str:
    lines = "".join(f"{ln}\n" for ln in import_lines)
    return f"""\
---
id: glossary
is_source_of_truth: true
---

# Glossary

## Governance

```glossary
governs: {governs}
{lines}```

## Definitions

{definitions}
## Confusable Pairs

None yet.

## Renames and deprecated terms

None yet.

## Reserved Targets

None.
"""


ENTRY_DEFS = """\
### working agent
```glossary
aliases: worker, write agent
short: The agent that performs an item's work.
```
The write-capable agent that executes an item.

It never reviews its own output.

### reviewing agent
The read-only agent that assesses a working agent's output and reports a
verdict to the operator.

### agent
Anything that acts on an item.

"""

PAYMENTS_DEFS = """\
### PAN
```glossary
aliases: primary account number, card number
short: The card number printed on a payment card.
```
The primary account number. A merchant that stores it takes on a liability
shift under the card networks' rules.

### chargeback
A reversal of a card payment that the issuer forces on the merchant.

"""

ISO_DEFS = (
    """\
### ISO 8583
The message format card networks use for authorization. """
    + ("x" * 200)
    + """

"""
)


@pytest.fixture
def tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A repository: docs/glossary.md imports docs/payments, which imports docs/payments/iso."""
    (tmp_path / ".git").mkdir()
    files = {
        "docs/glossary.md": glossary(ENTRY_DEFS, "imports: payments/glossary.md", governs="../"),
        "docs/payments/glossary.md": glossary(PAYMENTS_DEFS, "imports: iso/glossary.md"),
        "docs/payments/iso/glossary.md": glossary(ISO_DEFS),
    }
    for rel, text in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, list[str], str]:
    rc = gs.main(list(argv))
    cap = capsys.readouterr()
    return rc, model.split_lines(cap.out), cap.err


def line_of(path: Path, heading: str) -> int:
    return path.read_text(encoding="utf-8").split("\n").index(heading) + 1  # as sed counts


# --------------------------------------------------------------------------- #
# Listing, format, provenance                                                  #
# --------------------------------------------------------------------------- #


def test_no_query_lists_every_term_grouped_by_defining_file(tree: Path, capsys) -> None:
    # Load-bearing: PATH plus the line number is what an agent passes to sed or an editor.
    rc, out, err = run(capsys)
    assert rc == 0 and err == ""
    wa = line_of(tree / "docs/glossary.md", "### working agent")
    assert out[0] == "docs/glossary.md — entry glossary"
    assert out[1] == f"  {wa}: working agent"
    assert out[2].endswith(": reviewing agent") and out[3].endswith(": agent")
    assert out[4] == "docs/payments/glossary.md — imported by docs/glossary.md"
    pan = line_of(tree / "docs/payments/glossary.md", "### PAN")
    assert out[5] == f"  {pan}: PAN"
    assert out[7] == "docs/payments/iso/glossary.md — imported by docs/payments/glossary.md"
    assert out[8].endswith(": ISO 8583")
    assert out[-2] == ""
    assert out[-1].startswith("6 terms in 3 glossaries.")
    assert not any(" — The " in ln for ln in out[1:4])  # names only by default (behavior 6)


def test_line_numbers_are_right_aligned_within_a_group(tmp_path: Path, monkeypatch, capsys) -> None:
    (tmp_path / ".git").mkdir()
    (tmp_path / "docs").mkdir()
    defs = "".join(f"### term {i}\nDefinition {i}.\n\n" for i in range(40))
    (tmp_path / "docs/glossary.md").write_text(glossary(defs), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    _rc, out, _err = run(capsys)
    first, last = out[1], out[40]
    assert first.index(":") == last.index(":")
    assert first.startswith("   ") and last.startswith("  1")


def test_short_uses_field_then_first_body_line_cut(tree: Path, capsys) -> None:
    _rc, out, _err = run(capsys, "--short")
    text = "\n".join(out)
    assert ": working agent — The agent that performs an item's work." in text  # the short: field
    assert ": reviewing agent — The read-only agent that assesses a working agent's output and reports a" in text
    iso = next(ln for ln in out if ": ISO 8583 — " in ln)
    definition = iso.split(" — ", 1)[1]
    assert len(definition) == gs.ONE_LINE_LIMIT and definition.endswith("…")
    assert out[-1].endswith("--full prints whole entries.")


def test_full_prints_the_entry_verbatim_with_its_range_and_slug(tree: Path, capsys) -> None:
    # Load-bearing: provenance — the defining file, the line range, and the slug to link to.
    rc, out, _err = run(capsys, "--full", "--exact", "pan")
    path = tree / "docs/payments/glossary.md"
    source = path.read_text(encoding="utf-8").splitlines()
    start = line_of(path, "### PAN")
    end = source.index("shift under the card networks' rules.") + 1
    assert rc == 0
    assert out[0] == f"==> docs/payments/glossary.md:{start}-{end} #pan (imported by docs/glossary.md) <=="
    assert out[1 : 1 + (end - start + 1)] == source[start - 1 : end]
    assert out[-1] == "1 entry from 1 glossary."


def test_glossaries_tree(tree: Path, capsys) -> None:
    rc, out, _err = run(capsys, "--glossaries")
    assert rc == 0
    assert out[:3] == [
        "docs/glossary.md — entry glossary, 3 terms",
        "  docs/payments/glossary.md — 2 terms",
        "    docs/payments/iso/glossary.md — 1 term",
    ]
    assert out[-1] == "6 terms in 3 glossaries."


def test_glossary_option_and_pointer_carry_the_path(tree: Path, capsys) -> None:
    rc, out, _err = run(capsys, "-g", "docs/payments/glossary.md", "pan")
    assert rc == 0
    assert out[0] == "docs/payments/glossary.md — entry glossary"
    assert out[-1].endswith("Whole entry: glossarian-search -g docs/payments/glossary.md --full --exact <term>")
    rc, out2, _err = run(capsys, "--glossary=docs/payments/glossary.md", "pan")
    assert rc == 0 and out2[0] == out[0]


# --------------------------------------------------------------------------- #
# Matching and selection                                                       #
# --------------------------------------------------------------------------- #


def test_query_defaults_to_short_and_matches_case_insensitively(tree: Path, capsys) -> None:
    rc, out, _err = run(capsys, "Pan")
    assert rc == 0
    assert out[0] == "docs/payments/glossary.md — imported by docs/glossary.md"
    assert out[1].endswith(": PAN — The card number printed on a payment card.")
    assert out[-1].startswith('1 match for "Pan" in 1 glossary.')


def test_exact_matches_come_first_then_partial(tree: Path, capsys) -> None:
    _rc, out, _err = run(capsys, "--terms", "agent")
    names = [ln.split(": ", 1)[1] for ln in out[1:4]]
    assert names == ["agent", "working agent", "reviewing agent"]


def test_exact_keeps_only_exact_matches(tree: Path, capsys) -> None:
    _rc, out, _err = run(capsys, "--terms", "--exact", "agent")
    assert [ln.split(": ", 1)[1] for ln in out[1:-2]] == ["agent"]


def test_slug_form_and_multiword_query_are_exact(tree: Path, capsys) -> None:
    for argv in (["working-agent"], ["working", "agent"], ["Working   Agent"]):
        rc, out, _err = run(capsys, "--terms", "--exact", *argv)
        assert rc == 0 and out[1].endswith(": working agent")


def test_alias_match_is_noted(tree: Path, capsys) -> None:
    _rc, out, _err = run(capsys, "--terms", "worker")
    assert out[1].endswith(": working agent (alias: worker)")
    _rc, out, _err = run(capsys, "--terms", "account")
    assert out[1].endswith(": PAN (alias: primary account number)")


def test_text_fallback_when_no_name_matches(tree: Path, capsys) -> None:
    # Load-bearing: one call answers a lookup that only matches inside a definition.
    rc, out, _err = run(capsys, "liability shift")  # wraps across two body lines in the source
    assert rc == 0
    assert out[0] == 'no term or alias matches "liability shift"; 1 entry mentions it in the text:'
    assert out[2].split(": ", 1)[1].startswith("PAN (text) — ")


def test_text_flag_adds_text_matches_after_name_matches(tree: Path, capsys) -> None:
    # Without --text only the name/alias match is shown ...
    _rc, out, _err = run(capsys, "--terms", "card")
    assert [ln.split(": ", 1)[1] for ln in out[1:-2]] == ["PAN (alias: card number)"]
    # ... with it, entries that only mention the query follow, in each defining file.
    _rc, out, _err = run(capsys, "--terms", "--text", "card")
    assert out[0] == "docs/payments/glossary.md — imported by docs/glossary.md"
    assert [ln.split(": ", 1)[1] for ln in out[1:3]] == ["PAN (alias: card number)", "chargeback (text)"]
    assert out[3] == "docs/payments/iso/glossary.md — imported by docs/payments/glossary.md"
    assert out[4].endswith(": ISO 8583 (text)")


def test_exact_does_not_fall_back_to_text(tree: Path, capsys) -> None:
    rc, out, _err = run(capsys, "--exact", "liability shift")
    assert rc == 1 and out[0].startswith('no term, slug, or alias is exactly "liability shift"')


def test_query_is_literal_not_a_pattern(tree: Path, capsys) -> None:
    rc, _out, _err = run(capsys, "p.n")
    assert rc == 1
    # After `--` a word that looks like an option is a query word, not a usage error.
    rc, out, _err = run(capsys, "--", "--bogus")
    assert rc == 1 and out[0].startswith('no term, alias, or entry text matches "--bogus"')


# --------------------------------------------------------------------------- #
# No match, tolerance, usage, help                                             #
# --------------------------------------------------------------------------- #


def test_no_match_exit_1_with_closest_names(tree: Path, capsys) -> None:
    rc, out, _err = run(capsys, "chargebak")
    assert rc == 1
    assert out[0] == 'no term, alias, or entry text matches "chargebak" (6 terms in 3 glossaries)'
    assert out[1] == "closest: chargeback"
    rc, out, _err = run(capsys, "workr")
    assert rc == 1 and "worker (alias of working agent)" in out[1]


def test_broken_import_is_a_warning_and_the_rest_is_searched(tree: Path, capsys) -> None:
    # Load-bearing: lookup still works while a glossary is failing its check.
    entry = tree / "docs/glossary.md"
    entry.write_text(
        glossary(ENTRY_DEFS, "imports: payments/glossary.md", "imports: gone/glossary.md", governs="../"),
        encoding="utf-8",
    )
    rc, out, err = run(capsys, "pan")
    assert rc == 0 and out[1].endswith("payment card.")
    assert "warning: docs/glossary.md:" in err and "gone/glossary.md" in err
    assert "glossarian-check docs/glossary.md" in err


def test_import_cycle_is_a_warning_and_terminates(tree: Path, capsys) -> None:
    iso = tree / "docs/payments/iso/glossary.md"
    iso.write_text(glossary(ISO_DEFS, "imports: ../../glossary.md"), encoding="utf-8")
    rc, out, err = run(capsys)
    assert rc == 0 and out[-1].startswith("6 terms in 3 glossaries.")
    assert "import cycle" in err


@pytest.mark.parametrize(
    "argv",
    [
        ["--bogus"],
        ["--terms", "--full"],
        ["--glossaries", "pan"],
        ["--glossaries", "--full"],
        ["--exact"],
        ["-g"],
        ["--repo-root"],
        ["--repo-root", "no/such/dir"],
        ["-g", "docs/nope/glossary.md"],
    ],
)
def test_usage_and_path_errors_exit_2(tree: Path, capsys, argv: list[str]) -> None:
    rc, out, err = run(capsys, *argv)
    assert rc == 2 and out == []
    assert err.startswith("error: ") and "glossarian-search --help" in err


def test_default_glossary_missing_says_how_to_name_one(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    rc, _out, err = run(capsys, "pan")
    assert rc == 2 and "pass -g PATH" in err


def test_not_a_glossary_exit_2(tree: Path, capsys) -> None:
    (tree / "docs/readme.md").write_text("# Readme\n", encoding="utf-8")
    rc, _out, err = run(capsys, "-g", "docs/readme.md")
    assert rc == 2 and "is not a glossary" in err


def test_help_prints_usage_exit_0_reads_nothing(tmp_path: Path, monkeypatch, capsys) -> None:
    # Load-bearing: glossarian_install.sh --check runs glossarian-search --help.
    monkeypatch.chdir(tmp_path)  # no docs/glossary.md here: help must not read anything
    for argv in (["--help"], ["-h"], ["pan", "--help", "-g", "nope.md"]):
        rc, out, err = run(capsys, *argv)
        assert rc == 0 and err == ""
        assert out[0].startswith("Usage: glossarian-search") and any("Examples:" in ln for ln in out)


def test_search_writes_nothing(tree: Path, capsys) -> None:
    before = {p: p.read_bytes() for p in tree.rglob("*") if p.is_file()}
    for argv in ([], ["--short"], ["--full", "agent"], ["--glossaries"], ["nothing-matches-this"]):
        run(capsys, *argv)
    after = {p: p.read_bytes() for p in tree.rglob("*") if p.is_file()}
    assert before == after


# --------------------------------------------------------------------------- #
# Review round: line numbers, pointers, odd glossaries                         #
# --------------------------------------------------------------------------- #


def _single(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str) -> Path:
    (tmp_path / ".git").mkdir()
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/glossary.md").write_text(text, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    return tmp_path / "docs/glossary.md"


def test_line_numbers_agree_with_sed_when_a_body_holds_unusual_break_characters(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    # Load-bearing: PATH plus LINE is what an agent passes to sed, which breaks lines at \n only.
    defs = "### first\nA form feed\x0cand a line separator\u2028inside one line.\n\n### second\nAfter them.\n\n"
    path = _single(tmp_path, monkeypatch, glossary(defs))
    by_newline = path.read_text(encoding="utf-8").split("\n")
    second = by_newline.index("### second") + 1
    rc, out, _err = run(capsys, "second", "--full")
    assert rc == 0
    assert out[0] == f"==> docs/glossary.md:{second}-{second + 1} #second (entry glossary) <=="
    assert out[1:3] == by_newline[second - 1 : second + 1]


def test_whole_entry_pointer_carries_repo_root(tmp_path: Path, monkeypatch, capsys) -> None:
    # No .git here: the pointer must repeat --repo-root, or the pasted command fails.
    for rel, text in {
        "docs/glossary.md": glossary(ENTRY_DEFS, "imports: payments/glossary.md", governs="../"),
        "docs/payments/glossary.md": glossary(PAYMENTS_DEFS),
    }.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    rc, out, err = run(capsys, "pan", "-g", "docs/glossary.md", "--repo-root", ".")
    assert rc == 0 and err == ""
    assert out[-1].endswith("Whole entry: glossarian-search -g docs/glossary.md --repo-root . --full --exact <term>")
    rc, out, err = run(capsys, "-g", "docs/glossary.md", "--repo-root", ".", "--full", "--exact", "pan")
    assert rc == 0 and err == "" and out[1] == "### PAN"


def test_alias_note_marks_the_better_match_through_an_alias(tmp_path: Path, monkeypatch, capsys) -> None:
    # Behavior 3: the note is shown when the alias matched in a better tier than the name.
    defs = "### PAN number\n```glossary\naliases: pan\n```\nThe card number.\n\n### reviewing agent\n"
    defs += "```glossary\naliases: assessor\n```\nReads.\n\n"
    _single(tmp_path, monkeypatch, glossary(defs))
    _rc, out, _err = run(capsys, "pan")
    assert out[1].endswith(": PAN number (alias: pan) — The card number.")  # exact via alias, partial via name
    _rc, out, _err = run(capsys, "a")
    assert any(ln.endswith(": reviewing agent — Reads.") for ln in out)  # the name matched: no note


def test_one_line_definition_of_odd_entries(tmp_path: Path, monkeypatch, capsys) -> None:
    defs = (
        "### fielded\n```glossary\naliases: f\n```\n\nBody after the block.\n\n"  # a block without short:
        "### bare\n\n"  # a heading and nothing else
        "### last\nLast body.\n\n"
    )
    _single(tmp_path, monkeypatch, glossary(defs))
    rc, out, _err = run(capsys, "--short")
    assert rc == 0
    assert out[1].endswith(": fielded — Body after the block.")
    assert out[2].endswith(": bare")
    assert out[3].endswith(": last — Last body.")
    rc, out, _err = run(capsys, "bare", "--full")
    bare = int(out[0].split(":")[1].split("-")[0])
    assert out[0] == f"==> docs/glossary.md:{bare}-{bare} #bare (entry glossary) <==" and out[1] == "### bare"


def test_glossary_with_no_terms_exit_1(tmp_path: Path, monkeypatch, capsys) -> None:
    _single(tmp_path, monkeypatch, glossary(""))
    rc, out, _err = run(capsys)
    assert rc == 1 and out == ["no terms defined (0 terms in 1 glossary)"]
    rc, out, _err = run(capsys, "anything")
    assert rc == 1 and out[0].startswith('no term, alias, or entry text matches "anything"')
    rc, out, _err = run(capsys, "--glossaries")
    assert rc == 0 and out[0] == "docs/glossary.md — entry glossary, 0 terms"


def test_import_that_is_not_utf8_is_a_warning(tree: Path, capsys) -> None:
    (tree / "docs/payments/glossary.md").write_bytes(b"\xff\xfe\x00 not utf-8")
    rc, out, err = run(capsys, "agent")
    assert rc == 0 and "cannot read docs/payments/glossary.md" in err
    assert out[0] == "docs/glossary.md — entry glossary"


def test_unterminated_field_block_hides_later_entries(tmp_path: Path, monkeypatch, capsys) -> None:
    # Behavior 2: the search shows what the parser sees. An unclosed field block swallows the
    # entries after it; glossarian-check is what reports that.
    defs = "### open\n```glossary\naliases: o\n\n### swallowed\nBody.\n\n"
    _single(tmp_path, monkeypatch, glossary(defs))
    rc, out, _err = run(capsys)
    assert rc == 0 and [ln.split(": ")[1] for ln in out[1:-2]] == ["open"]


def test_symlinked_entry_shows_paths_that_lead_to_the_files(tmp_path: Path, monkeypatch, capsys) -> None:
    # Load-bearing (behavior 5): every printed PATH opens the file the terms came from.
    files = {
        "glossary.md": glossary("### root term\nNot imported.\n\n"),
        "docs/a/glossary.md": glossary("### a term\nImported.\n\n"),
        "docs/a/b/glossary.md": glossary("### b term\nEntry.\n\n", "imports: ../glossary.md"),
    }
    (tmp_path / ".git").mkdir()
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    (tmp_path / "link").symlink_to(tmp_path / "docs/a/b", target_is_directory=True)
    monkeypatch.chdir(tmp_path)
    rc, out, err = run(capsys, "-g", "link/glossary.md")
    assert rc == 0 and err == ""
    headers = [ln for ln in out if " — " in ln and not ln.startswith(" ")]
    assert headers == ["link/glossary.md — entry glossary", "docs/a/glossary.md — imported by link/glossary.md"]
    assert not any("root term" in ln for ln in out)


def test_glossaries_tree_of_a_very_deep_chain(tmp_path: Path, monkeypatch, capsys) -> None:
    (tmp_path / ".git").mkdir()
    depth = 1200
    for i in range(depth + 1):
        imp = (f"imports: ../n{i + 1}/glossary.md",) if i < depth else ()
        (tmp_path / f"n{i}").mkdir()
        (tmp_path / f"n{i}/glossary.md").write_text(glossary(f"### t{i}\nBody.\n\n", *imp), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    rc, out, _err = run(capsys, "-g", "n0/glossary.md", "--glossaries")
    assert rc == 0 and len(out) == depth + 3
    assert out[depth] == "  " * depth + f"n{depth}/glossary.md — 1 term"


def test_output_that_the_stream_cannot_encode_is_replaced_not_raised(tree: Path, monkeypatch) -> None:
    import io
    import sys

    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="ascii"))
    rc = gs.main(["pan"])
    sys.stdout.flush()
    text = raw.getvalue().decode("ascii")
    assert rc == 0 and "docs/payments/glossary.md ? imported by docs/glossary.md" in text


# --------------------------------------------------------------------------- #
# Second review round                                                          #
# --------------------------------------------------------------------------- #


def test_bare_carriage_return_does_not_shift_line_numbers(tmp_path: Path, monkeypatch, capsys) -> None:
    # Load-bearing: the oracle is the file's bytes split at \n, which is how sed counts.
    defs = "### first\nA definition\rof first.\n\n### second\nAfter it.\n\n"
    path = _single(tmp_path, monkeypatch, "placeholder")
    path.write_bytes(glossary(defs).encode())
    by_newline = path.read_bytes().split(b"\n")
    second = by_newline.index(b"### second") + 1
    rc, out, _err = run(capsys, "second", "--full")
    assert rc == 0 and out[0].startswith(f"==> docs/glossary.md:{second}-{second + 1} #second")
    path.write_bytes(glossary(defs).replace("\n", "\r\n").encode())  # a CRLF file: same numbers
    rc, out, _err = run(capsys, "second", "--full")
    assert rc == 0 and out[0].startswith(f"==> docs/glossary.md:{second}-{second + 1} #second")
    assert out[1] == "### second"


def test_tree_places_a_glossary_under_the_importer_the_listing_names(tmp_path: Path, monkeypatch, capsys) -> None:
    # entry imports a then b; a imports c; c imports b. b is first reached through c.
    (tmp_path / ".git").mkdir()
    files = {
        "docs/glossary.md": glossary("### e\nE.\n\n", "imports: a/glossary.md", "imports: b/glossary.md"),
        "docs/a/glossary.md": glossary("### a\nA.\n\n", "imports: ../c/glossary.md"),
        "docs/b/glossary.md": glossary("### b\nB.\n\n"),
        "docs/c/glossary.md": glossary("### c\nC.\n\n", "imports: ../b/glossary.md"),
    }
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    _rc, tree_out, _err = run(capsys, "--glossaries")
    assert tree_out[:4] == [
        "docs/glossary.md — entry glossary, 1 term",
        "  docs/a/glossary.md — 1 term",
        "    docs/c/glossary.md — 1 term",
        "      docs/b/glossary.md — 1 term",
    ]
    _rc, out, _err = run(capsys, "b", "--exact")
    assert out[0] == "docs/b/glossary.md — imported by docs/c/glossary.md"


def test_pointers_are_shell_quoted(tmp_path: Path, monkeypatch, capsys) -> None:
    import shlex

    root = tmp_path / "my repo"
    for rel, text in {
        "my docs/glossary.md": glossary(ENTRY_DEFS, "imports: gone/glossary.md"),
    }.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    rc, out, err = run(capsys, "agent", "-g", "my repo/my docs/glossary.md", "--repo-root", "my repo")
    assert rc == 0
    pointer = out[-1].split("Whole entry: ")[1]
    shown = ["-g", "my repo/my docs/glossary.md", "--repo-root", "my repo"]
    assert shlex.split(pointer) == ["glossarian-search", *shown, "--full", "--exact", "<term>"]
    check = err.split("run `")[1].split("` for")[0]
    assert shlex.split(check) == ["glossarian-check", "my repo/my docs/glossary.md", "--repo-root", "my repo"]


def test_reader_closing_the_pipe_ends_quietly(tree: Path, monkeypatch) -> None:
    # `glossarian-search | head -n 1`: no traceback, exit 0.
    class Closed:
        def write(self, _s: str) -> int:
            raise BrokenPipeError

        def flush(self) -> None:
            raise BrokenPipeError

        def fileno(self) -> int:
            raise ValueError("no descriptor")

    import sys

    monkeypatch.setattr(sys, "stdout", Closed())
    assert gs.main(["agent"]) == 0


# --------------------------------------------------------------------------- #
# Imported glossaries named `<name>_glossary.md`, sharing one directory        #
# --------------------------------------------------------------------------- #


def test_named_glossaries_in_one_directory_are_listed_under_their_own_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Load-bearing: the group header is the file an agent opens; two files in one directory
    # are told apart by name, and LINE is the heading's line in that file.
    (tmp_path / ".git").mkdir()
    files = {
        "docs/glossary.md": glossary(ENTRY_DEFS, "imports: glossary/payments_glossary.md", governs="../"),
        "docs/glossary/payments_glossary.md": glossary(PAYMENTS_DEFS, "imports: iso8583_glossary.md"),
        "docs/glossary/iso8583_glossary.md": glossary(ISO_DEFS),
    }
    for rel, text in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    rc, out, err = run(capsys, "--glossaries")
    assert rc == 0 and err == ""
    assert [ln.split(" — ")[0] for ln in out[:3]] == [
        "docs/glossary.md",
        "  docs/glossary/payments_glossary.md",
        "    docs/glossary/iso8583_glossary.md",
    ]
    rc, out, _err = run(capsys, "--exact", "pan")
    assert rc == 0
    assert out[0] == "docs/glossary/payments_glossary.md — imported by docs/glossary.md"
    assert out[1].startswith(f"  {line_of(Path('docs/glossary/payments_glossary.md'), '### PAN')}: PAN")
    rc, out, _err = run(capsys, "--full", "--exact", "iso 8583")
    assert rc == 0
    start = line_of(Path("docs/glossary/iso8583_glossary.md"), "### ISO 8583")
    assert out[0].startswith(f"==> docs/glossary/iso8583_glossary.md:{start}-")
    assert out[0].endswith("#iso-8583 (imported by docs/glossary/payments_glossary.md) <==")
