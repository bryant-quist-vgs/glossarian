"""test_glossary_format_check — tests for glossarian.glossary_format_check, contract v7.

v7 coverage (appended at the end of the file):
  - Rule 4b: `imports` is an allowed Governance key.
  - Rule 4c: the pure-text API checks import syntax and follows nothing; on disk a valid
    import is clean and the OK line counts imported entries; a missing file, a non-glossary,
    a path outside the repository, a cycle, and a self-import are each reported at the line
    that declares them; every imported glossary is validated against its own location and
    its violations carry its path (`Violation.path`, `validate_tree` reports).
  - Rule 5c: `see` and `reserved-for` resolve into imported glossaries, never from an
    imported glossary back to its importer.
  - Rule 6b: a term slug defined twice across the import graph is `import-duplicate-term`
    in the later file, while each imported glossary stays valid on its own.
  - Rule 7: fix hints and the summary line name the imported file; nothing is written.

v6 coverage (appended at the end of the file):
  - Rule 4 (v6): `## Reserved Targets` is the fifth required section.
  - Rule 4b: the Governance field block — missing block, missing `governs`, unknown key,
    malformed value (absolute / home-relative / URL), and the filesystem half: a scope that
    escapes the repository root, one that excludes the glossary, a missing directory, and the
    `--repo-root` override; the pure-text API skips the filesystem half.
  - Rule 5c/5d (v6): `reserved-for` is open — it must name a `reserved-for-target: true`
    term; `reserved-for-target` must be true/false; each target needs a row under
    `## Reserved Targets` and each row must name a target.
  - Rule 7 (v6): fixable violations carry `fix`, the report prints the `glossarian-fix`
    hint and the summary count, and non-fixable ones do not.

Coverage (one test or more per contract rule / load-bearing behavior). The linter is pure
*policy* over the glossarian.model parse:
  - Happy path: a fully compliant glossary validates clean (exit 0, entry count).
  - Rule 2 (front matter): missing block, unterminated block, wrong id, and the
    is_source_of_truth recommendation as a non-fatal warning.
  - Rule 3 (H1): missing, duplicate, and mis-named top-level heading.
  - Rule 4 (sections): missing section, casing mismatch, out-of-order sections, extra
    sections permitted, and a duplicate required section flagged (F3).
  - Rule 5 (definition shape, v4 relaxed): bold-paragraph entry, empty body, missing blank
    line between blocks, wrong heading level, empty Definitions section, AND a multi-paragraph
    body with blank lines + a table validating clean (no longer flagged as stray).
  - Rule 5b (v4): a polluted term heading — parenthetical qualifier, inline alias, co-defined
    slash, arrow — is rejected; a clean term-only heading is not.
  - Rule 5c (v4): the ```glossary``` field block — unknown key rejected, invalid reserved-for
    rejected, dangling `see` rejected, valid block accepted.
  - Rule 6 (slugs): duplicate term-heading slug, via the shared github_slug (the
    exhaustive slug cases live in test_github_slug.py).
  - Behavior 7: collects all violations rather than stopping at the first.
  - Fence-awareness: a `###` inside a fenced code block is not treated as a heading.
  - Capability boundary: exit 2 on missing/unreadable path; the script never writes.
  - Behavior 8 (v5): -h/--help prints usage to stdout, exits 0, reads nothing (load-bearing
    for the installer's --check).

Run with:  uv run pytest tests/test_glossary_format_check.py
"""

from __future__ import annotations

from pathlib import Path

from glossarian import glossary_format_check as gfc

# --------------------------------------------------------------------------- #
# Fixtures                                                                     #
# --------------------------------------------------------------------------- #

VALID = """\
---
id: glossary
is_source_of_truth: true
---

# Glossary

Intro prose pointing readers at the sections below.

## Governance

```glossary
governs: ../
```

Rules about how the glossary is maintained.

## Definitions

### working agent
The write-capable agent that performs an item's work.

### human_holds
A completability gate value; the human holds the token.

## Confusable Pairs

| Term | Confusable with | Distinction |
|---|---|---|
| a | b | c |

## Renames and deprecated terms

| Avoid | Use | Why |
|---|---|---|
| x | y | z |

## Reserved Targets

None.
"""

GOVERNANCE_BLOCK = "```glossary\ngoverns: ../\n```\n\n"


def repo_glossary(tmp_path: Path, text: str = VALID) -> Path:
    """Write `text` as <tmp>/repo/docs/glossary.md inside a fake repository (a `.git` dir)."""
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    docs = tmp_path / "repo" / "docs"
    docs.mkdir()
    p = docs / "glossary.md"
    p.write_text(text, encoding="utf-8")
    return p


def msgs(text: str) -> list[str]:
    """Violation messages from validate(), order-independent for assertions."""
    violations, _warnings, _count = gfc.validate(text)
    return [v.msg for v in violations]


def warns(text: str) -> list[str]:
    _v, warnings, _c = gfc.validate(text)
    return warnings


def has(substr: str, items: list[str]) -> bool:
    return any(substr in it for it in items)


# --------------------------------------------------------------------------- #
# Happy path                                                                   #
# --------------------------------------------------------------------------- #


def test_valid_glossary_is_clean() -> None:
    violations, warnings, count = gfc.validate(VALID)
    assert violations == []
    assert warnings == []
    assert count == 2  # two ### term entries; table rows in other sections ignored


def test_valid_glossary_main_exit_zero(tmp_path: Path) -> None:
    assert gfc.main([str(repo_glossary(tmp_path))]) == 0


# --------------------------------------------------------------------------- #
# Rule 2 — front matter                                                        #
# --------------------------------------------------------------------------- #


def test_missing_frontmatter() -> None:
    text = VALID.split("---\n", 2)[2]  # drop the leading front-matter block
    assert has("missing front matter", msgs(text))


def test_unterminated_frontmatter() -> None:
    text = "---\nid: glossary\n# Glossary\n"  # no closing ---
    assert has("unterminated front matter", msgs(text))


def test_wrong_id_is_violation() -> None:
    text = VALID.replace("id: glossary", "id: not-glossary")
    assert has("id: glossary", msgs(text))


def test_missing_is_source_of_truth_is_warning_not_violation() -> None:
    text = VALID.replace("is_source_of_truth: true\n", "")
    # Load-bearing: rule 2 says is_source_of_truth absence is advisory, not fatal.
    assert msgs(text) == []
    assert has("is_source_of_truth", warns(text))


# --------------------------------------------------------------------------- #
# Rule 3 — top-level heading                                                   #
# --------------------------------------------------------------------------- #


def test_missing_h1() -> None:
    text = VALID.replace("# Glossary\n", "", 1)
    assert has("missing top-level `# Glossary`", msgs(text))


def test_multiple_h1() -> None:
    text = VALID.replace("## Governance", "# Glossary\n\n## Governance", 1)
    assert has("more than one top-level heading", msgs(text))


def test_wrong_h1_name() -> None:
    text = VALID.replace("# Glossary", "# Glosary", 1)
    assert has("must be `# Glossary`", msgs(text))


# --------------------------------------------------------------------------- #
# Rule 4 — required sections, casing, order                                    #
# --------------------------------------------------------------------------- #


def test_missing_required_section() -> None:
    text = VALID.replace("## Governance\n\n" + GOVERNANCE_BLOCK + "Rules about how the glossary is maintained.\n\n", "")
    assert has("missing required section `## Governance`", msgs(text))


def test_section_casing_mismatch_is_violation() -> None:
    # The live glossary uses `## Confusable pairs` (lowercase p); the spec requires `Pairs`.
    text = VALID.replace("## Confusable Pairs", "## Confusable pairs")
    assert has("missing required section `## Confusable Pairs`", msgs(text))


def test_wrong_section_order() -> None:
    # Swap Governance and Definitions so the required four appear out of canonical order.
    text = VALID.replace(
        "## Governance\n\n" + GOVERNANCE_BLOCK + "Rules about how the glossary is maintained.\n\n## Definitions",
        "## Definitions",
    )
    text = text.replace(
        "## Confusable Pairs",
        "## Governance\n\n" + GOVERNANCE_BLOCK + "Moved out of order.\n\n## Confusable Pairs",
    )
    assert has("malformed section order", msgs(text))


def test_extra_section_is_allowed() -> None:
    # An additional ## section interspersed is not a violation (required-present policy).
    text = VALID.replace(
        "## Confusable Pairs",
        "## Reserved for sister projects\n\nNeighbouring vocab.\n\n## Confusable Pairs",
    )
    assert msgs(text) == []


def test_duplicate_required_section_flagged() -> None:
    # F3 fix: a repeated required `##` section must be flagged, not silently tolerated.
    text = VALID.replace(
        "## Confusable Pairs",
        "## Definitions\n\n### dupe\nbody.\n\n## Confusable Pairs",
    )
    assert has("duplicate required section `## Definitions`", msgs(text))


# --------------------------------------------------------------------------- #
# Rule 5 — definition-entry shape                                              #
# --------------------------------------------------------------------------- #


def test_bold_paragraph_entry_rejected() -> None:
    text = VALID.replace(
        "### working agent\nThe write-capable agent that performs an item's work.",
        "**working agent**\nThe write-capable agent that performs an item's work.",
    )
    assert has("bold-paragraph entry", msgs(text))


def test_empty_definition_body() -> None:
    text = VALID.replace(
        "### human_holds\nA completability gate value; the human holds the token.",
        "### human_holds\n",
    )
    assert has("empty definition body", msgs(text))


def test_missing_blank_line_between_entries() -> None:
    text = VALID.replace(
        "### working agent\nThe write-capable agent that performs an item's work.\n\n### human_holds",
        "### working agent\nThe write-capable agent that performs an item's work.\n### human_holds",
    )
    assert has("missing blank line", msgs(text))


def test_wrong_term_heading_level() -> None:
    text = VALID.replace("### working agent", "#### working agent")
    assert has("must be level `###`", msgs(text))


def test_empty_definitions_section() -> None:
    text = VALID.replace(
        "### working agent\nThe write-capable agent that performs an item's work.\n\n"
        "### human_holds\nA completability gate value; the human holds the token.\n\n",
        "",
    )
    assert has("no definition entries", msgs(text))


# --------------------------------------------------------------------------- #
# Rule 6 — slugs                                                               #
# --------------------------------------------------------------------------- #


def test_duplicate_term_slug() -> None:
    # "working agent" and "working-agent" both slug to "working-agent".
    text = VALID.replace(
        "### human_holds\nA completability gate value; the human holds the token.",
        "### working-agent\nA collision with the working agent slug.",
    )
    assert has("duplicate term-heading slug 'working-agent'", msgs(text))


def test_slug_is_the_shared_library_function() -> None:
    # F2: the slug used to build term-heading slugs is the shared github_slug, not a local
    # copy, so it cannot drift from gather_reference_terms (2.2). The slug is consumed in
    # glossarian.model now; assert the wiring there plus a representative case.
    from glossarian import model
    from glossarian.github_slug import github_slug

    assert model.github_slug is github_slug
    assert github_slug("working agent") == "working-agent"


# --------------------------------------------------------------------------- #
# Rule 5 (v4 relaxed body) — multi-paragraph / table bodies are clean          #
# --------------------------------------------------------------------------- #


def test_relaxed_body_with_blank_lines_and_table_is_clean() -> None:
    # Load-bearing (rule 5, v4): a term body may span blank lines and contain a table; the
    # second paragraph and the table rows are body, NOT orphan/stray violations.
    text = VALID.replace(
        "### working agent\nThe write-capable agent that performs an item's work.",
        "### working agent\nThe write-capable agent that performs an item's work.\n\n"
        "A second paragraph after a blank line.\n\n| a | b |\n|---|---|\n| 1 | 2 |",
    )
    assert msgs(text) == []


def test_field_block_only_no_prose_is_empty_body() -> None:
    # body_line_count excludes the field block (model v2), so a field-block-only entry
    # still flags as empty-bodied (rule 5).
    text = VALID.replace(
        "### human_holds\nA completability gate value; the human holds the token.",
        "### human_holds\n```glossary\naliases: hold\n```",
    )
    assert has("empty definition body", msgs(text))


def test_mid_section_bold_entry_rejected() -> None:
    # Load-bearing (F1 regression guard): an unconverted `**bold**` entry sitting BETWEEN two
    # converted `###` entries — the partial-migration state — must be flagged, not silently
    # absorbed into the preceding definition's body. This is the relaxed-body regression the
    # assessment caught; the test pins that the detection is restored.
    text = VALID.replace(
        "### working agent\nThe write-capable agent that performs an item's work.",
        "### working agent\nThe write-capable agent that performs an item's work.\n\n"
        "**leftover unconverted entry**\nNever converted to a heading during migration.",
    )
    msg = msgs(text)
    assert has("unexpected bold-paragraph entry where a `###` term heading was expected", msg)
    # the bold entry is not counted as a real definition
    _v, _w, count = gfc.validate(text)
    assert count == 2


def test_bold_first_body_line_not_flagged() -> None:
    # A bold lead on the first body line is legitimate body, not a stray (no false positive).
    text = VALID.replace(
        "### working agent\nThe write-capable agent that performs an item's work.",
        "### working agent\n**Bold lead** then prose, one paragraph.",
    )
    assert not has("where a `###` term heading was expected", msgs(text))


# --------------------------------------------------------------------------- #
# Rule 5b (v4) — term heading is the canonical term only                       #
# --------------------------------------------------------------------------- #


def test_heading_with_parenthetical_qualifier_rejected() -> None:
    # `### Verification (the act)` slugs to `verification-the-act`, not `#verification`.
    text = VALID.replace("### working agent", "### working agent (the act)")
    assert has("term heading must contain only the canonical term", msgs(text))


def test_heading_with_inline_alias_rejected() -> None:
    text = VALID.replace("### working agent", "### working agent (alias: **doer**)")
    assert has("term heading must contain only the canonical term", msgs(text))


def test_heading_with_codefined_slash_rejected() -> None:
    text = VALID.replace("### working agent", "### managed_by / worker")
    assert has("term heading must contain only the canonical term", msgs(text))


def test_heading_with_arrow_rejected() -> None:
    text = VALID.replace("### working agent", "### requirements→items LLM")
    assert has("term heading must contain only the canonical term", msgs(text))


def test_clean_heading_not_flagged() -> None:
    # underscores and hyphens are legitimate (human_holds, capability-grant); not flagged.
    assert not has("term heading must contain only the canonical term", msgs(VALID))


# --------------------------------------------------------------------------- #
# Rule 5c (v4) — the ```glossary``` field block                                #
# --------------------------------------------------------------------------- #


def _with_field_block(body: str) -> str:
    return VALID.replace(
        "### working agent\nThe write-capable agent that performs an item's work.",
        f"### working agent\n```glossary\n{body}\n```\nThe write-capable agent that performs an item's work.",
    )


def test_valid_field_block_is_clean() -> None:
    text = _with_field_block("aliases: doer\nshort: completes one item end to end\nconfusable: assessor LLM")
    assert msgs(text) == []


def test_unknown_field_key_rejected() -> None:
    text = _with_field_block("definition: not an allowed key")
    assert has("unknown field-block key `definition`", msgs(text))


def test_reserved_for_must_name_a_reserved_target() -> None:
    # v6: `reserved-for` is open, but its value must be the slug of a reserved-target term.
    text = _with_field_block("reserved-for: martians")
    assert has("`reserved-for: martians` in term `working agent` does not name a reserved target", msgs(text))


def test_reserved_for_resolving_to_target_accepted() -> None:
    text = _with_field_block("reserved-for: human_holds")
    text = text.replace("### human_holds\n", "### human_holds\n```glossary\nreserved-for-target: true\n```\n").replace(
        "## Reserved Targets\n\nNone.", RESERVED_TABLE + "| [human_holds](glossary.md#human_holds) | gate | | |"
    )
    assert not has("reserved", msgs(text))


RESERVED_TABLE = "## Reserved Targets\n\n| Target | What it is | Local | Remote |\n|---|---|---|---|\n"


def test_dangling_see_rejected() -> None:
    text = _with_field_block("see: nonexistent-term")
    assert has("does not resolve", msgs(text))


def test_see_resolves_to_existing_slug() -> None:
    # human_holds is a real term in VALID; `see: human_holds` resolves to its slug.
    text = _with_field_block("see: human_holds")
    assert not has("does not resolve", msgs(text))


def test_unterminated_field_block_rejected() -> None:
    # F3: an unclosed ```glossary``` fence gets a specific diagnostic at the fence line,
    # not just a misleading downstream "empty definition body".
    text = VALID.replace(
        "### working agent\nThe write-capable agent that performs an item's work.",
        "### working agent\n```glossary\naliases: doer\nthis fence is never closed",
    )
    assert has("unterminated ```glossary``` field block", msgs(text))


# --------------------------------------------------------------------------- #
# Behavior 7 — collect all violations                                          #
# --------------------------------------------------------------------------- #


def test_collects_multiple_violations() -> None:
    text = VALID.replace("id: glossary", "id: wrong").replace("### working agent", "#### working agent")
    found = msgs(text)
    assert has("id: glossary", found)
    assert has("must be level `###`", found)
    assert len(found) >= 2  # not fail-fast


# --------------------------------------------------------------------------- #
# Fence-awareness                                                              #
# --------------------------------------------------------------------------- #


def test_heading_inside_code_fence_ignored() -> None:
    # A fenced `## Definitions` / `### term` example must not be read as real headings.
    # Without fence-awareness the fake `## Definitions` in Governance would shadow the
    # real section and break entry counting, so this is a true discriminator.
    text = VALID.replace(
        "Rules about how the glossary is maintained.",
        "Example of the format:\n\n```\n## Definitions\n### sample term\nsample body\n```",
    )
    violations, _w, count = gfc.validate(text)
    assert violations == []  # fenced lines are inert
    assert count == 2  # the real ## Definitions still has exactly two entries


# --------------------------------------------------------------------------- #
# Capability boundary — exit codes and read-only                              #
# --------------------------------------------------------------------------- #


def test_missing_file_exit_2(tmp_path: Path) -> None:
    assert gfc.main([str(tmp_path / "nope.md")]) == 2


def test_directory_path_exit_2(tmp_path: Path) -> None:
    # A directory is unreadable as a file -> exit 2, not a crash.
    assert gfc.main([str(tmp_path)]) == 2


def test_violations_exit_one(tmp_path: Path) -> None:
    p = tmp_path / "g.md"
    p.write_text("# Glossary\n", encoding="utf-8")  # missing front matter + sections
    assert gfc.main([str(p)]) == 1


def test_script_never_writes(tmp_path: Path) -> None:
    # Load-bearing capability boundary: validator is read-only — no file output.
    p = repo_glossary(tmp_path)
    before_listing = sorted(str(x) for x in tmp_path.rglob("*"))
    before_content = p.read_text(encoding="utf-8")
    gfc.main([str(p)])
    gfc.main([str(p), "--quiet"])
    assert sorted(str(x) for x in tmp_path.rglob("*")) == before_listing  # no new files
    assert p.read_text(encoding="utf-8") == before_content  # input untouched


def test_help_prints_usage_exit_0_reads_nothing(tmp_path: Path, capsys) -> None:
    # Load-bearing behavior 8: glossarian_install.sh --check runs `glossarian-check --help`.
    for flag in ("--help", "-h"):
        rc = gfc.main([flag])
        out = capsys.readouterr().out
        assert rc == 0
        assert out.startswith("Usage: glossarian-check")
        assert "--quiet" in out
    # Help wins even when a missing path is also given (nothing is read -> not exit 2).
    assert gfc.main([str(tmp_path / "nope.md"), "--help"]) == 0
    capsys.readouterr()
    # Negative control: without the flag the same missing path is exit 2.
    assert gfc.main([str(tmp_path / "nope.md")]) == 2


def test_quiet_suppresses_output(tmp_path: Path, capsys) -> None:
    p = tmp_path / "g.md"
    p.write_text("# Glossary\n", encoding="utf-8")
    rc = gfc.main([str(p), "--quiet"])
    out = capsys.readouterr().out
    assert rc == 1  # still reports failure via exit code
    assert out == ""  # but prints nothing


# --------------------------------------------------------------------------- #
# v6 — Rule 4: the fifth required section                                      #
# --------------------------------------------------------------------------- #


def test_reserved_targets_is_required_and_fixable() -> None:
    text = VALID.replace("\n## Reserved Targets\n\nNone.\n", "")
    violations, _w, _c = gfc.validate(text)
    v = next(v for v in violations if v.code == "section-missing")
    assert "`## Reserved Targets`" in v.msg
    assert v.fix is not None and "append `## Reserved Targets`" in v.fix


def test_reserved_targets_must_be_last_in_order() -> None:
    renames = "## Renames and deprecated terms\n\n| Avoid | Use | Why |\n|---|---|---|\n| x | y | z |\n\n"
    text = VALID.replace(
        renames + "## Reserved Targets\n\nNone.\n",
        "## Reserved Targets\n\nNone.\n\n## Renames and deprecated terms\n\nNone yet.\n",
    )
    assert has("malformed section order", msgs(text))


# --------------------------------------------------------------------------- #
# v6 — Rule 4b: the Governance field block and the `governs` scope             #
# --------------------------------------------------------------------------- #


def codes(text: str, **kw: object) -> list[str]:
    violations, _w, _c = gfc.validate(text, **kw)  # type: ignore[arg-type]
    return [v.code for v in violations]


def test_governance_block_missing_is_violation() -> None:
    text = VALID.replace(GOVERNANCE_BLOCK, "")
    assert "governance-block-missing" in codes(text)


def test_governs_key_missing_is_violation() -> None:
    text = VALID.replace("governs: ../", "scope: ../")
    found = codes(text)
    assert "governs-missing" in found and "governance-key-unknown" in found


def test_governs_absolute_home_and_url_rejected_without_filesystem() -> None:
    for bad in ("/etc", "~/docs", "https://example.com/docs"):
        assert "governs-invalid" in codes(VALID.replace("governs: ../", f"governs: {bad}")), bad
    assert "governs-invalid" not in codes(VALID.replace("governs: ../", "governs: ../../../../../"))  # text API: no fs


def test_governs_escaping_repo_root_rejected_on_disk(tmp_path: Path) -> None:
    # Load-bearing: no glossary may govern above its repository root.
    p = repo_glossary(tmp_path, VALID.replace("governs: ../", "governs: ../../"))
    violations, _w, _c = gfc.validate(p.read_text(encoding="utf-8"), glossary_path=p)
    assert any(v.code == "governs-invalid" and "escapes the repository root" in v.msg for v in violations)
    assert gfc.main([str(p)]) == 1


def test_governs_must_contain_the_glossary(tmp_path: Path) -> None:
    p = repo_glossary(tmp_path)
    (tmp_path / "repo" / "src").mkdir()
    text = VALID.replace("governs: ../", "governs: ../src")
    p.write_text(text, encoding="utf-8")
    violations, _w, _c = gfc.validate(text, glossary_path=p)
    assert any(v.code == "governs-invalid" and "does not contain the glossary" in v.msg for v in violations)


def test_governs_missing_directory_rejected(tmp_path: Path) -> None:
    p = repo_glossary(tmp_path, VALID.replace("governs: ../", "governs: ../nope"))
    assert gfc.main([str(p)]) == 1


def test_governs_dot_and_repo_root_override(tmp_path: Path) -> None:
    # `.` is the glossary's own directory; --repo-root bounds the scope when no .git exists.
    docs = tmp_path / "plain" / "docs"
    docs.mkdir(parents=True)
    p = docs / "glossary.md"
    p.write_text(VALID.replace("governs: ../", "governs: ."), encoding="utf-8")
    assert gfc.main([str(p)]) == 1  # no .git above, no override -> cannot bound the scope
    assert gfc.main([str(p), "--repo-root", str(tmp_path / "plain")]) == 0
    assert gfc.main([str(p), f"--repo-root={tmp_path / 'plain'}"]) == 0


def test_bad_usage_exits_2(tmp_path: Path) -> None:
    p = repo_glossary(tmp_path)
    assert gfc.main([str(p), "--repo-root"]) == 2
    assert gfc.main([str(p), "--bogus"]) == 2
    assert gfc.main([str(p), "extra"]) == 2


# --------------------------------------------------------------------------- #
# v6 — Rule 5d: reserved targets                                               #
# --------------------------------------------------------------------------- #


def _with_target(rows: str, flag: str = "true") -> str:
    text = VALID.replace("### human_holds\n", f"### human_holds\n```glossary\nreserved-for-target: {flag}\n```\n")
    return text.replace("## Reserved Targets\n\nNone.", RESERVED_TABLE + rows)


def test_reserved_target_needs_a_row() -> None:
    assert "reserved-target-no-row" in codes(_with_target(""))


def test_reserved_row_link_or_plain_text_names_target() -> None:
    assert "reserved-target-no-row" not in codes(_with_target("| [gate](glossary.md#human_holds) | g | | |"))
    assert codes(_with_target("| `human_holds` | g | ~/x | https://x |")) == []


def test_reserved_row_naming_non_target_is_violation() -> None:
    text = _with_target(
        "| [human_holds](glossary.md#human_holds) | g | | |\n| [working agent](glossary.md#working-agent) | g | | |"
    )
    assert "reserved-row-unknown" in codes(text)


def test_reserved_for_target_false_is_not_a_target() -> None:
    text = _with_target("", flag="false")
    assert "reserved-target-no-row" not in codes(text)
    assert "field-reserved-for-target-value" in codes(_with_target("", flag="yes"))


def test_reserved_for_term_form_gets_fix_hint() -> None:
    text = _with_target("| [human_holds](glossary.md#human_holds) | g | | |")
    text = text.replace(
        "### working agent\n", "### working agent\n```glossary\nreserved-for: Human_Holds, martians\n```\n"
    )
    violations, _w, _c = gfc.validate(text)
    rf = [v for v in violations if v.code == "field-reserved-for-unresolved"]
    assert len(rf) == 2
    assert any(v.fix and "as the slug `human_holds`" in v.fix for v in rf)  # github_slug form offered
    assert any(v.fix is None for v in rf)  # martians cannot be guessed


# --------------------------------------------------------------------------- #
# v6 — Rule 7: fix hints in the report                                         #
# --------------------------------------------------------------------------- #


def test_fixable_violations_print_fix_command(tmp_path: Path, capsys) -> None:
    text = VALID.replace("## Confusable Pairs", "## Confusable pairs").replace("is_source_of_truth: true\n", "")
    p = repo_glossary(tmp_path, text)
    assert gfc.main([str(p)]) == 1
    out = capsys.readouterr().out
    assert f"fixable: `glossarian-fix {p}` would rename `## Confusable pairs` to `## Confusable Pairs`" in out
    assert "would add `is_source_of_truth: true`" in out
    assert f"2 issues can be repaired automatically: run `glossarian-fix {p}`" in out


def test_non_fixable_violation_has_no_hint(tmp_path: Path, capsys) -> None:
    p = repo_glossary(tmp_path, VALID.replace("### working agent", "### working (agent)"))
    gfc.main([str(p)])
    out = capsys.readouterr().out
    assert "  fixable:" not in out and "can be repaired automatically" not in out


# --------------------------------------------------------------------------- #
# v7 — imports (rules 4b, 4c, 5c, 6b, 7)                                       #
# --------------------------------------------------------------------------- #


def composed(definitions: str, *import_lines: str, governs: str = ".", source_of_truth: bool = True) -> str:
    """A compliant glossary with the given Definitions body and `imports:` lines."""
    lines = "".join(f"{ln}\n" for ln in import_lines)
    sot = "is_source_of_truth: true\n" if source_of_truth else ""
    return (
        f"---\nid: glossary\n{sot}---\n\n# Glossary\n\n## Governance\n\n"
        f"```glossary\ngoverns: {governs}\n{lines}```\n\n## Definitions\n\n{definitions}\n"
        "## Confusable Pairs\n\nNone yet.\n\n## Renames and deprecated terms\n\nNone yet.\n\n"
        "## Reserved Targets\n\nNone.\n"
    )


def composed_repo(tmp_path: Path, files: dict[str, str]) -> Path:
    """A fake repository holding `files`; returns its root."""
    root = tmp_path / "repo"
    (root / ".git").mkdir(parents=True)
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return root


ALPHA = "### alpha\nThe first term.\n"
BETA = "### beta\nThe second term.\n"


def test_imports_key_is_allowed_in_governance_block() -> None:
    assert codes(composed(ALPHA, "imports: shared/glossary.md")) == []


def test_text_only_api_checks_import_syntax_but_follows_nothing() -> None:
    text = composed(ALPHA, "imports: shared/glossary.md", "imports: ../notes.md, /abs/glossary.md")
    violations, _w, _c = gfc.validate(text)
    assert [v.code for v in violations] == ["import-invalid", "import-invalid"]
    bad_line = text.splitlines().index("imports: ../notes.md, /abs/glossary.md") + 1
    assert {v.line for v in violations} == {bad_line}


def test_valid_import_is_clean_and_ok_line_counts_imported_entries(tmp_path: Path, capsys) -> None:
    root = composed_repo(
        tmp_path,
        {
            "docs/glossary.md": composed(ALPHA, "imports: shared/glossary.md", governs="../"),
            "docs/shared/glossary.md": composed(BETA + "\n### gamma\nThe third term.\n"),
        },
    )
    p = root / "docs/glossary.md"
    assert gfc.main([str(p)]) == 0
    assert capsys.readouterr().out == f"OK: {p} — 1 definition entry (+ 2 in 1 imported glossary)\n"


def test_violation_in_imported_glossary_is_reported_under_its_path(tmp_path: Path, capsys) -> None:
    # Load-bearing: glossarian-check on the entry answers "is the whole composed glossary valid".
    root = composed_repo(
        tmp_path,
        {
            "docs/glossary.md": composed(ALPHA, "imports: shared/glossary.md", governs="../"),
            "docs/shared/glossary.md": composed("### beta\n"),  # empty body
        },
    )
    p = root / "docs/glossary.md"
    shared = root / "docs/shared/glossary.md"
    assert gfc.main([str(p)]) == 1
    out = capsys.readouterr().out
    assert f"{shared}:" in out and "empty definition body" in out
    assert "OK:" not in out
    violations, _w, count = gfc.validate(p.read_text(encoding="utf-8"), glossary_path=p)
    assert count == 1
    assert [(v.code, v.path) for v in violations] == [("term-empty-body", shared)]
    reports = gfc.validate_tree(p.read_text(encoding="utf-8"), glossary_path=p)
    assert [(r.path, r.imported, len(r.violations)) for r in reports] == [(p, False, 0), (shared, True, 1)]


def test_broken_imports_are_reported_at_their_line(tmp_path: Path) -> None:
    root = composed_repo(
        tmp_path,
        {
            "docs/glossary.md": composed(
                ALPHA,
                "imports: gone/glossary.md",
                "imports: page/glossary.md",
                "imports: ../../outside/glossary.md",
                governs="../",
            ),
            "docs/page/glossary.md": "# Not a glossary\n",
        },
    )
    p = root / "docs/glossary.md"
    text = p.read_text(encoding="utf-8")
    violations, _w, _c = gfc.validate(text, glossary_path=p)
    first = text.splitlines().index("imports: gone/glossary.md") + 1
    assert [(v.code, v.line) for v in violations] == [
        ("import-missing", first),
        ("import-not-a-glossary", first + 1),
        ("import-outside-repo", first + 2),
    ]


def test_circular_import_fails_the_check(tmp_path: Path, capsys) -> None:
    # Load-bearing: a circular import fails glossarian-check.
    root = composed_repo(
        tmp_path,
        {
            "docs/glossary.md": composed(ALPHA, "imports: a/glossary.md", governs="../"),
            "docs/a/glossary.md": composed(BETA, "imports: ../b/glossary.md"),
            "docs/b/glossary.md": composed("### gamma\nThird.\n", "imports: ../a/glossary.md"),
        },
    )
    p = root / "docs/glossary.md"
    assert gfc.main([str(p)]) == 1
    out = capsys.readouterr().out
    assert out.count("closes an import cycle") == 1
    assert f"{root / 'docs/b/glossary.md'}:" in out and " → " in out
    self_import = composed_repo(tmp_path / "self", {"docs/glossary.md": composed(ALPHA, "imports: glossary.md")})
    q = self_import / "docs/glossary.md"
    assert [v.code for v in gfc.validate(q.read_text(encoding="utf-8"), glossary_path=q)[0]] == ["import-cycle"]


def test_see_and_reserved_for_resolve_into_imported_glossaries(tmp_path: Path) -> None:
    target = "### lacey\n```glossary\nreserved-for-target: true\n```\nA sister project.\n"
    shared = composed(BETA + "\n" + target).replace(
        "## Reserved Targets\n\nNone.\n", "## Reserved Targets\n\n| Target |\n|---|\n| lacey |\n"
    )
    entry_defs = "### alpha\n```glossary\nsee: beta\nreserved-for: lacey\n```\nThe first term.\n"
    root = composed_repo(
        tmp_path,
        {
            "docs/glossary.md": composed(entry_defs, "imports: shared/glossary.md", governs="../"),
            "docs/shared/glossary.md": shared,
        },
    )
    p = root / "docs/glossary.md"
    assert gfc.validate(p.read_text(encoding="utf-8"), glossary_path=p)[0] == []
    # Without the import the same fields dangle.
    alone = composed(entry_defs)
    assert set(codes(alone)) == {"field-see-unresolved", "field-reserved-for-unresolved"}


def test_imported_glossary_cannot_reference_its_importer(tmp_path: Path) -> None:
    root = composed_repo(
        tmp_path,
        {
            "docs/glossary.md": composed(ALPHA, "imports: shared/glossary.md", governs="../"),
            "docs/shared/glossary.md": composed("### beta\n```glossary\nsee: alpha\n```\nThe second term.\n"),
        },
    )
    p = root / "docs/glossary.md"
    violations, _w, _c = gfc.validate(p.read_text(encoding="utf-8"), glossary_path=p)
    assert [(v.code, v.path) for v in violations] == [("field-see-unresolved", root / "docs/shared/glossary.md")]


def test_term_defined_twice_across_the_import_graph(tmp_path: Path) -> None:
    # Load-bearing: one entry per term across a composed glossary.
    root = composed_repo(
        tmp_path,
        {
            "docs/glossary.md": composed(ALPHA, "imports: a/glossary.md, b/glossary.md", governs="../"),
            "docs/a/glossary.md": composed("### Alpha\nAgain.\n\n" + BETA),
            "docs/b/glossary.md": composed(BETA),
        },
    )
    p = root / "docs/glossary.md"
    violations, _w, _c = gfc.validate(p.read_text(encoding="utf-8"), glossary_path=p)
    assert [(v.code, v.path) for v in violations] == [
        ("import-duplicate-term", root / "docs/a/glossary.md"),
        ("import-duplicate-term", root / "docs/b/glossary.md"),
    ]
    assert f"already defined at {p}:" in violations[0].msg
    assert f"already defined at {root / 'docs/a/glossary.md'}:" in violations[1].msg
    # Each imported glossary is valid on its own: the clash exists only from the importer's side.
    a = root / "docs/a/glossary.md"
    assert gfc.validate(a.read_text(encoding="utf-8"), glossary_path=a)[0] == []


def test_fix_hint_and_summary_name_the_imported_file(tmp_path: Path, capsys) -> None:
    root = composed_repo(
        tmp_path,
        {
            "docs/glossary.md": composed(ALPHA, "imports: shared/glossary.md", governs="../"),
            "docs/shared/glossary.md": composed(BETA, source_of_truth=False),
        },
    )
    p = root / "docs/glossary.md"
    shared = root / "docs/shared/glossary.md"
    assert gfc.main([str(p)]) == 0  # a warning does not fail the check
    out = capsys.readouterr().out
    assert f"{shared}: warning: " in out
    assert f"`glossarian-fix {shared}` would add" in out
    assert out.rstrip().endswith(f"1 issue can be repaired automatically: run `glossarian-fix {shared}`")


def test_imported_glossary_is_checked_against_its_own_location(tmp_path: Path) -> None:
    root = composed_repo(
        tmp_path,
        {
            "docs/glossary.md": composed(ALPHA, "imports: shared/glossary.md", governs="../"),
            "docs/shared/glossary.md": composed(BETA, governs="../../../"),  # escapes the repository
        },
    )
    p = root / "docs/glossary.md"
    violations, _w, _c = gfc.validate(p.read_text(encoding="utf-8"), glossary_path=p)
    assert [(v.code, v.path) for v in violations] == [("governs-invalid", root / "docs/shared/glossary.md")]


def test_check_reads_imports_and_writes_nothing(tmp_path: Path) -> None:
    root = composed_repo(
        tmp_path,
        {
            "docs/glossary.md": composed(ALPHA, "imports: shared/glossary.md", governs="../"),
            "docs/shared/glossary.md": composed("### beta\n"),
        },
    )
    before = {f: f.read_bytes() for f in root.rglob("*") if f.is_file()}
    gfc.main([str(root / "docs/glossary.md"), "--quiet"])
    assert before == {f: f.read_bytes() for f in root.rglob("*") if f.is_file()}


def test_diamond_import_is_not_a_duplicate_definition(tmp_path: Path) -> None:
    # The shared glossary is reached by two routes and loaded once: its terms are defined once.
    root = composed_repo(
        tmp_path,
        {
            "docs/glossary.md": composed(ALPHA, "imports: a/glossary.md", "imports: b/glossary.md", governs="../"),
            "docs/a/glossary.md": composed(BETA, "imports: ../shared/glossary.md"),
            "docs/b/glossary.md": composed("### gamma\nThird.\n", "imports: ../shared/glossary.md"),
            "docs/shared/glossary.md": composed("### delta\nFourth.\n"),
        },
    )
    p = root / "docs/glossary.md"
    reports = gfc.validate_tree(p.read_text(encoding="utf-8"), glossary_path=p)
    assert [len(r.violations) for r in reports] == [0, 0, 0, 0]
    assert [r.path.parent.name for r in reports] == ["docs", "a", "shared", "b"]


def test_cycle_through_in_memory_entry_text(tmp_path: Path) -> None:
    # The entry's text is passed in (as glossarian-fix does); on disk the entry has no imports.
    root = composed_repo(
        tmp_path,
        {
            "docs/glossary.md": composed(ALPHA, governs="../"),
            "docs/a/glossary.md": composed(
                "### beta\n```glossary\nsee: alpha\n```\nSecond.\n", "imports: ../glossary.md"
            ),
        },
    )
    p = root / "docs/glossary.md"
    text = composed(ALPHA, "imports: a/glossary.md", governs="../")
    violations, _w, count = gfc.validate(text, glossary_path=p)
    assert count == 1
    # The cycle is reported once, in the glossary that closes it; and even inside a cycle an
    # imported glossary cannot `see` a term of the glossary that imports it (rule 5c).
    assert sorted((v.code, v.path) for v in violations) == [
        ("field-see-unresolved", root / "docs/a/glossary.md"),
        ("import-cycle", root / "docs/a/glossary.md"),
    ]


# --------------------------------------------------------------------------- #
# v7 — imported glossaries named `<name>_glossary.md`, sharing one directory   #
# --------------------------------------------------------------------------- #


def test_named_glossaries_in_one_directory_are_validated_as_one_graph(tmp_path: Path, capsys) -> None:
    # `see` in the entry resolves in a glossary two imports down; both imports sit in docs/glossary/.
    root = composed_repo(
        tmp_path,
        {
            "docs/glossary.md": composed(
                "### alpha\n```glossary\nsee: gamma\n```\nThe first term.\n",
                "imports: glossary/payments_glossary.md",
                governs="../",
            ),
            "docs/glossary/payments_glossary.md": composed(BETA, "imports: iso8583_glossary.md"),
            "docs/glossary/iso8583_glossary.md": composed("### gamma\nThe third term.\n"),
        },
    )
    p = root / "docs/glossary.md"
    assert gfc.main([str(p)]) == 0
    assert capsys.readouterr().out == f"OK: {p} — 1 definition entry (+ 2 in 2 imported glossaries)\n"
    # Each file is also a valid glossary by itself.
    assert gfc.main([str(root / "docs/glossary/payments_glossary.md"), "--quiet"]) == 0
    assert gfc.main([str(root / "docs/glossary/iso8583_glossary.md"), "--quiet"]) == 0


def test_duplicate_term_and_cycle_between_named_glossaries_in_one_directory(tmp_path: Path) -> None:
    # Load-bearing: one entry per term, and no cycle, whatever the files are called.
    root = composed_repo(
        tmp_path,
        {
            "docs/glossary.md": composed(
                ALPHA, "imports: glossary/a_glossary.md", "imports: glossary/b_glossary.md", governs="../"
            ),
            "docs/glossary/a_glossary.md": composed(BETA, "imports: b_glossary.md"),
            "docs/glossary/b_glossary.md": composed("### Alpha\nAgain.\n", "imports: a_glossary.md"),
        },
    )
    p = root / "docs/glossary.md"
    violations, _w, _c = gfc.validate(p.read_text(encoding="utf-8"), glossary_path=p)
    assert sorted((v.code, v.path) for v in violations) == [
        ("import-cycle", root / "docs/glossary/b_glossary.md"),
        ("import-duplicate-term", root / "docs/glossary/b_glossary.md"),
    ]


def test_import_of_a_file_with_no_glossary_name_is_import_invalid(tmp_path: Path) -> None:
    root = composed_repo(
        tmp_path,
        {
            "docs/glossary.md": composed(ALPHA, "imports: glossary/payments.md", governs="../"),
            "docs/glossary/payments.md": composed(BETA),
        },
    )
    p = root / "docs/glossary.md"
    violations, _w, _c = gfc.validate(p.read_text(encoding="utf-8"), glossary_path=p)
    assert [v.code for v in violations] == ["import-invalid"]
    assert "must name a file called `glossary.md` or `<name>_glossary.md`" in violations[0].msg
