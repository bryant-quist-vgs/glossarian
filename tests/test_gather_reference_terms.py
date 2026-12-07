"""test_gather_reference_terms — tests for glossarian.gather_reference_terms, contract v4.

v4 file names (the last blocks of the file): `<name>_glossary.md#slug` links are extracted in
bare and path-prefixed form and resolve like `glossary.md` links; several glossaries share a
directory; a mistyped path is `missing-glossary`; an existing `<name>_glossary.md` that is
not a glossary (no `id: glossary`, undecodable, or a symlink that is not followed) is not a
reference (2b); `my-glossary.md#` and `_glossary.md#` are not matches; the behavior-4b walk
finds an importing glossary with such a name.

v4 coverage (appended at the end of the file): a document may link to a glossary that a
glossary governing it imports, directly or transitively (4b), and not otherwise; the
importing glossary is found by the repository walk even outside the scanned root, never in
a dot-directory; the entry glossary may link to its own imports; a link to a term that
moved into an import is `unresolved-anchor` with a `defined in` hint in the JSON and the
text report (4c); an import cycle does not hang the resolver.

v3 coverage (appended at the end of the file): link paths resolve relative to the linking
file (a `docs/`-prefixed link from a subdirectory is `missing-glossary`); a linking file
outside the glossary's `governs` scope is `out-of-scope`; a target without `id: glossary`
is `not-a-glossary`; a glossary with an unsafe/absent `governs` is `invalid-scope`; several
glossaries are reported side by side; `--glossary` narrows the report; `--repo-root` bounds
the scope; the JSON carries `glossaries` and per-reference `status`.

Coverage (one or more tests per contract behavior / load-bearing annotation):
  - Behavior 1 (scan set): archived docs (front-matter `archived: true`) are skipped;
    files_scanned counts the non-archived `*.md` set.
  - Behavior 2 (extract refs): direct, relative (`./`, `../`), and path-prefixed
    (`docs/glossary.md#`) link forms; duplicate references on one line deduplicate to a
    single file:line; underscore and hyphenated slugs; `myglossary.md#` is NOT a match.
  - Behaviors 3 & 4 (anchor set + resolution): anchors are github_slug of every heading
    (section headings like `definitions` resolve too); a hand-written slug github_slug
    would not emit (the `requirements → items LLM` arrow case, and a bold-paragraph
    glossary) is reported unresolved — GitHub-fidelity via the shared github_slug.
  - Behavior 5 (up-front validation): `--verbose` with `--terms-only` and an invalid
    `--verbose N` are usage errors (exit 2); a pre-existing `--json` target exits 2 and is
    never clobbered; a missing `--json` parent dir exits 2; (v2) -h/--help prints usage,
    exits 0, and reads nothing (load-bearing for the installer's --check).
  - Behavior 6 (render): default scope lists resolved + unresolved; `--failures` only
    unresolved; `--terms-only` names only; `--verbose [N]` context-window math — N=0, N=1,
    default N=3, clamping at the file's first/last line (a window spanning two lines).
  - Behavior 7/8 (JSON + exit code): the machine JSON shape; exit 0 (all resolve), 1
    (some unresolved), 2 (bad path); the JSON FILE artifact is written even under --quiet.
  - Capability boundary: the only write is the explicit `--json FILE`; no doc/glossary
    file is ever modified.

Run with:  uv run pytest tests/test_gather_reference_terms.py
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from glossarian import gather_reference_terms as grt
from glossarian.github_slug import github_slug

# --------------------------------------------------------------------------- #
# Fixtures                                                                     #
# --------------------------------------------------------------------------- #

# A glossary whose definitions are real `###` headings (post-migration shape), plus an
# arrow term whose github_slug keeps the arrow.
GLOSSARY = """\
---
id: glossary
---

# Glossary

## Governance

```glossary
governs: ../
```

## Definitions

### working agent
The write-capable agent.

### human_holds
A gate value held by the human.

### requirements → items LLM
Splits requirements into items.
"""

# refs.md line map (1-based):
#  2: two working-agent links on ONE line (dedup), 3: underscore slug,
#  4: arrow-mismatch (unresolved), 5: ghost (unresolved).
REFS_MD = (
    "# Refs\n"
    "Inline [working agent](glossary.md#working-agent), repeat [again](glossary.md#working-agent).\n"
    "Underscore [holds](glossary.md#human_holds).\n"
    "Arrow mismatch [req](glossary.md#requirements-items-llm).\n"
    "Ghost [g](glossary.md#ghost-term).\n"
)

# A subdir doc exercising the relative (`../`) link form, including to a section anchor.
SYS_MD = "# Sys\nRelative [wa](../glossary.md#working-agent).\nSection [def](../glossary.md#definitions).\n"

# Archived: must be skipped; its reference must never appear in the findings.
ARCHIVED_MD = "---\narchived: true\n---\n# Archived\n[no](glossary.md#archived-only).\n"


def make_tree(tmp_path: Path, glossary_text: str, docs: dict[str, str]) -> Path:
    """Write docs/glossary.md + the given docs under a fresh docs/ root inside a fake repository
    (tmp_path/.git bounds every `governs` scope); return the root."""
    (tmp_path / ".git").mkdir(exist_ok=True)
    root = tmp_path / "docs"
    root.mkdir()
    (root / "glossary.md").write_text(glossary_text, encoding="utf-8")
    for rel, content in docs.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return root


def run_json(tmp_path: Path, root: Path, *flags: str) -> tuple[int, dict | None]:
    """Run with --quiet --json FILE and return (exit_code, parsed findings)."""
    out = tmp_path / "out.json"
    rc = grt.main([str(root), "--glossary", str(root / "glossary.md"), "--quiet", "--json", str(out), *flags])
    data = json.loads(out.read_text(encoding="utf-8")) if out.exists() else None
    return rc, data


def std_tree(tmp_path: Path) -> Path:
    return make_tree(tmp_path, GLOSSARY, {"refs.md": REFS_MD, "diagrams/sys.md": SYS_MD, "archived.md": ARCHIVED_MD})


def T(data: dict, slug: str) -> dict:
    """The term finding for `slug` (v3 keys are `<glossary>#<slug>`; the std tree has one glossary)."""
    matches = [v for k, v in data["terms"].items() if k.endswith(f"#{slug}")]
    assert len(matches) == 1, f"expected one finding for {slug}, got {list(data['terms'])}"
    return matches[0]


def has_term(data: dict, slug: str) -> bool:
    return any(k.endswith(f"#{slug}") for k in data["terms"])


# --------------------------------------------------------------------------- #
# Happy path + resolution (behaviors 3, 4, 8)                                  #
# --------------------------------------------------------------------------- #


def test_resolution_summary_and_exit_code(tmp_path: Path) -> None:
    rc, data = run_json(tmp_path, std_tree(tmp_path))
    s = data["summary"]
    assert s["terms_total"] == 5
    assert s["resolved"] == 3  # working-agent, human_holds, definitions
    assert s["unresolved"] == 2  # requirements-items-llm (arrow), ghost-term
    assert s["result"] == "FAILED"
    assert rc == 1  # Load-bearing: callers gate on the exit code, 1 == some link unresolved


def test_all_resolved_exits_zero(tmp_path: Path) -> None:
    # Every reference lands on a heading anchor -> exit 0.
    root = make_tree(tmp_path, GLOSSARY, {"d.md": "[a](glossary.md#working-agent) [b](glossary.md#human_holds)\n"})
    rc, data = run_json(tmp_path, root)
    assert data["summary"]["result"] == "OK"
    assert rc == 0


def test_section_heading_resolves(tmp_path: Path) -> None:
    # Load-bearing behavior 3: the anchor set is ALL headings, not Definitions terms only,
    # so a link to `#definitions` resolves.
    _rc, data = run_json(tmp_path, std_tree(tmp_path))
    assert T(data, "definitions")["resolved"] is True


def test_arrow_slug_fidelity(tmp_path: Path) -> None:
    # Load-bearing behavior 4: the heading slug keeps the arrow (github_slug fidelity), so a
    # hand-written hyphen-only inbound slug does NOT resolve. Proves the shared slug is used.
    assert github_slug("requirements → items LLM") == "requirements-→-items-llm"
    _rc, data = run_json(tmp_path, std_tree(tmp_path))
    assert T(data, "requirements-items-llm")["resolved"] is False


def test_bold_paragraph_glossary_resolves_nothing(tmp_path: Path) -> None:
    # The pre-migration glossary defines terms as bold paragraphs (not headings); none of
    # the term anchors exist, so the term links are unresolved (the tool's 2.4 evidence).
    bold = (
        "---\nid: glossary\n---\n\n# Glossary\n\n## Governance\n\n```glossary\ngoverns: ../\n```\n\n"
        "## Definitions\n\n**working agent**\nThe agent.\n"
    )
    root = make_tree(tmp_path, bold, {"d.md": "[wa](glossary.md#working-agent)\n"})
    rc, data = run_json(tmp_path, root)
    assert T(data, "working-agent")["resolved"] is False
    assert T(data, "working-agent")["status"] == "unresolved-anchor"
    assert rc == 1


# --------------------------------------------------------------------------- #
# Reference extraction (behavior 2)                                            #
# --------------------------------------------------------------------------- #


def test_link_forms_all_extracted(tmp_path: Path) -> None:
    # Load-bearing behavior 2: direct and relative (../) forms resolve to the same glossary.
    _rc, data = run_json(tmp_path, std_tree(tmp_path))
    files_for_wa = {r["file"] for r in T(data, "working-agent")["references"]}
    # direct (refs.md) + relative ../glossary.md (diagrams/sys.md) both counted
    assert any(f.endswith("refs.md") for f in files_for_wa)
    assert any(f.endswith("sys.md") for f in files_for_wa)
    # the section anchor linked relatively from the subdir doc resolves too
    assert any(r["file"].endswith("sys.md") for r in T(data, "definitions")["references"])


def test_duplicate_references_on_one_line_dedupe(tmp_path: Path) -> None:
    # Load-bearing behavior 2: two working-agent links share refs.md:2 -> one file:line.
    _rc, data = run_json(tmp_path, std_tree(tmp_path))
    refs = T(data, "working-agent")["references"]
    refs_in_refs_md = [r for r in refs if r["file"].endswith("refs.md")]
    assert refs_in_refs_md == [
        {"file": refs_in_refs_md[0]["file"], "line": 2, "status": "resolved", "hint": None}
    ]  # one, line 2
    assert T(data, "working-agent")["reference_count"] == len(refs)


def test_underscore_and_hyphen_slugs(tmp_path: Path) -> None:
    # Load-bearing behavior 2: underscore slugs (human_holds) and hyphenated (working-agent)
    # are both captured verbatim (underscores preserved by github_slug).
    _rc, data = run_json(tmp_path, std_tree(tmp_path))
    assert has_term(data, "human_holds") and T(data, "human_holds")["resolved"] is True
    assert has_term(data, "working-agent")


def test_myglossary_basename_not_matched(tmp_path: Path) -> None:
    # Basename must be exactly glossary.md: `myglossary.md#x` is NOT an inbound reference.
    root = make_tree(tmp_path, GLOSSARY, {"d.md": "[x](myglossary.md#working-agent)\n"})
    _rc, data = run_json(tmp_path, root)
    assert data["terms"] == {}


# --------------------------------------------------------------------------- #
# Scan set / archived skip (behavior 1)                                        #
# --------------------------------------------------------------------------- #


def test_archived_doc_skipped(tmp_path: Path) -> None:
    # Load-bearing behavior 1: skip files whose front matter has archived: true.
    _rc, data = run_json(tmp_path, std_tree(tmp_path))
    assert not has_term(data, "archived-only")
    assert data["files_scanned"] == 3  # glossary.md + refs.md + diagrams/sys.md
    assert not any("archived.md" in f for f in data["files"])


# --------------------------------------------------------------------------- #
# Reporting — scope & detail (behavior 6)                                      #
# --------------------------------------------------------------------------- #


def test_default_scope_lists_resolved_and_unresolved(tmp_path: Path, capsys) -> None:
    grt.main([str(std_tree(tmp_path)), "--glossary", str(tmp_path / "docs" / "glossary.md")])
    out = capsys.readouterr().out
    assert "Resolved (3):" in out
    assert "Unresolved (2):" in out
    assert out.rstrip().endswith("FAILED")
    assert "Files scanned: 3 | Glossaries: 1 | Terms resolved: 3 | Terms unresolved: 2" in out


def test_failures_scope_omits_resolved(tmp_path: Path, capsys) -> None:
    grt.main([str(std_tree(tmp_path)), "--glossary", str(tmp_path / "docs" / "glossary.md"), "--failures"])
    out = capsys.readouterr().out
    assert "Resolved (" not in out
    assert "Unresolved (2):" in out
    assert "ghost-term" in out and "#working-agent" not in out


def test_terms_only_omits_file_lines(tmp_path: Path, capsys) -> None:
    grt.main([str(std_tree(tmp_path)), "--glossary", str(tmp_path / "docs" / "glossary.md"), "--terms-only"])
    out = capsys.readouterr().out
    assert "ghost-term" in out
    assert ".md:" not in out  # no per-reference file:line lines


# --------------------------------------------------------------------------- #
# --verbose context-window math (behavior 6)                                   #
# --------------------------------------------------------------------------- #

# Single-reference docs so exactly ONE verbose block renders (isolating the window math).
# TOP_DOC: the only reference is on line 1; BOTTOM_DOC: the only reference is on line 5.
TOP_DOC = (
    "[first](glossary.md#working-agent) on line one\n"  # 1
    "beta\n"  # 2
    "gamma\n"  # 3
    "delta\n"  # 4
    "epsilon\n"  # 5
)
BOTTOM_DOC = (
    "alpha\n"  # 1
    "beta\n"  # 2
    "gamma\n"  # 3
    "delta\n"  # 4
    "[last](glossary.md#working-agent)\n"  # 5
)


def _verbose_out(tmp_path: Path, capsys, doc: str, *flags: str) -> str:
    root = make_tree(tmp_path, GLOSSARY, {"v.md": doc})
    grt.main([str(root), "--glossary", str(root / "glossary.md"), *flags])
    return capsys.readouterr().out


def test_verbose_n0_quotes_only_reference_line(tmp_path: Path, capsys) -> None:
    out = _verbose_out(tmp_path, capsys, TOP_DOC, "--verbose", "0")
    assert "    1  [first](glossary.md#working-agent) on line one" in out
    assert "    2  beta" not in out  # N=0 -> only the reference's own line


def test_verbose_n1_spans_two_lines_clamped_at_top(tmp_path: Path, capsys) -> None:
    # Load-bearing behavior 6: clamping at the file's start. Reference on line 1, N=1, the
    # window is lines 1 to 2 (a context window spanning two physical lines).
    out = _verbose_out(tmp_path, capsys, TOP_DOC, "--verbose", "1")
    assert "    1  [first](glossary.md#working-agent) on line one" in out
    assert "    2  beta" in out
    assert "    3  gamma" not in out


def test_verbose_default_n3(tmp_path: Path, capsys) -> None:
    # --verbose with no N defaults to 3: reference on line 1 -> window lines 1 to 4 (top clamp).
    out = _verbose_out(tmp_path, capsys, TOP_DOC, "--verbose")
    assert "    4  delta" in out
    assert "    5  epsilon" not in out  # 1+3=4, clamped below line 5


def test_verbose_clamps_at_file_end(tmp_path: Path, capsys) -> None:
    # Load-bearing behavior 6: reference on the last line (5), N=3 -> window lines 2 to 5.
    out = _verbose_out(tmp_path, capsys, BOTTOM_DOC, "--verbose", "3")
    assert "    2  beta" in out
    assert "    5  [last](glossary.md#working-agent)" in out
    assert "    1  alpha" not in out  # 5-3=2, clamped above line 1


# --------------------------------------------------------------------------- #
# Up-front validation / usage errors (behavior 5)                              #
# --------------------------------------------------------------------------- #


def test_help_prints_usage_exit_0_reads_nothing(tmp_path: Path, capsys) -> None:
    # Load-bearing behavior 5 (v2): glossarian_install.sh --check runs `glossarian-gather --help`.
    for flag in ("--help", "-h"):
        rc = grt.main([flag])
        out = capsys.readouterr().out
        assert rc == 0
        assert out.startswith("Usage: glossarian-gather")
        assert "--glossary PATH" in out
    # Help wins over a missing docs root and even over an otherwise-fatal flag conflict.
    assert grt.main([str(tmp_path / "nope"), "--verbose", "--terms-only", "--help"]) == 0
    capsys.readouterr()
    # Negative control: the same argv without --help is a usage error.
    assert grt.main([str(tmp_path / "nope"), "--verbose", "--terms-only"]) == 2


def test_verbose_with_terms_only_is_usage_error() -> None:
    assert grt.main(["--verbose", "--terms-only"]) == 2  # mutually exclusive


def test_invalid_verbose_n_is_usage_error() -> None:
    assert grt.main(["--verbose=-1"]) == 2  # negative
    assert grt.main(["--verbose=foo"]) == 2  # non-integer


def test_preexisting_json_target_exits_2_and_is_not_clobbered(tmp_path: Path) -> None:
    # Load-bearing behavior 5: a pre-existing --json target exits 2 and is never overwritten.
    root = std_tree(tmp_path)
    out = tmp_path / "exists.json"
    out.write_text("ORIGINAL", encoding="utf-8")
    rc = grt.main([str(root), "--glossary", str(root / "glossary.md"), "--json", str(out)])
    assert rc == 2
    assert out.read_text(encoding="utf-8") == "ORIGINAL"  # untouched


def test_json_parent_dir_missing_exits_2(tmp_path: Path) -> None:
    root = std_tree(tmp_path)
    target = tmp_path / "nope" / "sub" / "r.json"
    assert grt.main([str(root), "--glossary", str(root / "glossary.md"), "--json", str(target)]) == 2


# --------------------------------------------------------------------------- #
# JSON shape + --quiet artifact (behaviors 7, 8)                               #
# --------------------------------------------------------------------------- #


def test_json_shape_is_the_machine_contract(tmp_path: Path) -> None:
    # Load-bearing: the JSON shape is the contract for downstream consumers (2.4/5.1, CI).
    _rc, data = run_json(tmp_path, std_tree(tmp_path))
    assert set(data) == {"docs_root", "glossary", "glossaries", "files_scanned", "files", "terms", "summary"}
    assert set(data["summary"]) == {
        "files_scanned",
        "glossaries",
        "terms_total",
        "resolved",
        "unresolved",
        "references_by_status",
        "result",
    }
    term = T(data, "working-agent")
    assert set(term) == {"glossary", "slug", "resolved", "status", "reference_count", "references"}
    assert set(term["references"][0]) == {"file", "line", "status", "hint"}
    (ginfo,) = data["glossaries"].values()
    assert set(ginfo) == {"exists", "is_glossary", "anchor_count", "governs", "scope", "error", "imports"}
    assert ginfo["governs"] == "../" and ginfo["error"] is None
    # deterministic ordering: terms keys sorted, references sorted by (file, line)
    assert list(data["terms"]) == sorted(data["terms"])
    refs = T(data, "working-agent")["references"]
    assert refs == sorted(refs, key=lambda r: (r["file"], r["line"]))


def test_quiet_writes_json_but_no_stdout(tmp_path: Path, capsys) -> None:
    # Load-bearing: --quiet suppresses all reporting but the --json FILE artifact is written.
    root = std_tree(tmp_path)
    out = tmp_path / "q.json"
    rc = grt.main([str(root), "--glossary", str(root / "glossary.md"), "--quiet", "--json", str(out)])
    captured = capsys.readouterr()
    assert rc == 1
    assert captured.out == "" and captured.err == ""
    assert out.exists()  # artifact still produced


def test_json_to_stdout_replaces_text_report(tmp_path: Path, capsys) -> None:
    root = std_tree(tmp_path)
    grt.main([str(root), "--glossary", str(root / "glossary.md"), "--json"])
    out = capsys.readouterr().out
    data = json.loads(out)  # stdout is JSON, not the text report
    assert data["summary"]["result"] == "FAILED"
    assert "Scanning:" not in out


# --------------------------------------------------------------------------- #
# Path errors + capability boundary                                            #
# --------------------------------------------------------------------------- #


def test_missing_docs_root_exits_2(tmp_path: Path) -> None:
    assert grt.main([str(tmp_path / "nope")]) == 2


def test_missing_glossary_exits_2(tmp_path: Path) -> None:
    root = std_tree(tmp_path)
    assert grt.main([str(root), "--glossary", str(tmp_path / "ghost.md")]) == 2


def test_only_write_is_json_file_inputs_untouched(tmp_path: Path) -> None:
    # Load-bearing capability boundary: the sole write is --json FILE; docs/glossary never
    # modified, and no other files appear.
    root = std_tree(tmp_path)
    before = {p: p.read_text(encoding="utf-8") for p in sorted(root.rglob("*.md"))}
    before_names = sorted(p.name for p in tmp_path.rglob("*"))

    grt.main([str(root), "--glossary", str(root / "glossary.md"), "--quiet"])  # no --json
    assert sorted(p.name for p in tmp_path.rglob("*")) == before_names  # nothing created

    out = tmp_path / "report.json"
    grt.main([str(root), "--glossary", str(root / "glossary.md"), "--quiet", "--json", str(out)])
    assert out.exists()  # the one declared write
    for p, content in before.items():
        assert p.read_text(encoding="utf-8") == content  # every input byte-for-byte unchanged


# --------------------------------------------------------------------------- #
# v3 — path resolution, governed scope, several glossaries                      #
# --------------------------------------------------------------------------- #


def test_docs_prefixed_link_from_subdir_is_missing_glossary(tmp_path: Path) -> None:
    # v3: paths resolve relative to the linking file, as GitHub does. From docs/diagrams/,
    # `docs/glossary.md` names docs/diagrams/docs/glossary.md, which does not exist.
    root = make_tree(tmp_path, GLOSSARY, {"diagrams/s.md": "[d](docs/glossary.md#working-agent)\n"})
    out = tmp_path / "r.json"
    rc = grt.main([str(root), "--quiet", "--json", str(out)])  # no --glossary filter
    data = json.loads(out.read_text(encoding="utf-8"))
    assert rc == 1
    assert T(data, "working-agent")["status"] == "missing-glossary"
    missing = next(g for g in data["glossaries"].values() if not g["exists"])
    assert missing["is_glossary"] is False


def test_link_from_outside_scope_is_out_of_scope(tmp_path: Path) -> None:
    # Load-bearing v3: a glossary governing only its own directory does not cover a sibling.
    glossary = GLOSSARY.replace("governs: ../", "governs: .")
    root = make_tree(tmp_path, glossary, {"in.md": "[a](glossary.md#working-agent)\n"})
    outside = tmp_path / "notes"
    outside.mkdir()
    (outside / "o.md").write_text("[b](../docs/glossary.md#working-agent)\n", encoding="utf-8")
    rc = grt.main([str(tmp_path), "--quiet", "--json", str(tmp_path / "r.json")])
    data = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    assert rc == 1
    term = T(data, "working-agent")
    statuses = {Path(r["file"]).name: r["status"] for r in term["references"]}
    assert statuses == {"in.md": "resolved", "o.md": "out-of-scope"}
    assert term["status"] == "out-of-scope" and term["resolved"] is False
    assert root.exists()


def test_target_without_glossary_id_is_not_a_glossary(tmp_path: Path) -> None:
    root = make_tree(tmp_path, GLOSSARY.replace("id: glossary", "id: notes"), {"d.md": "[a](glossary.md#x)\n"})
    rc, data = run_json(tmp_path, root)
    assert rc == 1 and T(data, "x")["status"] == "not-a-glossary"


def test_glossary_with_unsafe_or_missing_governs_is_invalid_scope(tmp_path: Path) -> None:
    cases = {
        "escape": GLOSSARY.replace("governs: ../", "governs: ../../../"),
        "absent": GLOSSARY.replace("governs: ../\n", ""),
    }
    for name, glossary in cases.items():
        base = tmp_path / name
        base.mkdir()
        root = make_tree(base, glossary, {"d.md": "[a](glossary.md#working-agent)\n"})
        rc, data = run_json(base, root)
        assert rc == 1
        assert T(data, "working-agent")["status"] == "invalid-scope"
        (ginfo,) = data["glossaries"].values()
        assert ginfo["error"]


def test_two_glossaries_reported_side_by_side(tmp_path: Path, capsys) -> None:
    root = make_tree(tmp_path, GLOSSARY, {"d.md": "[a](glossary.md#working-agent) [k](../kb/glossary.md#kb-term)\n"})
    kb = tmp_path / "kb"
    kb.mkdir()
    (kb / "glossary.md").write_text(
        GLOSSARY.replace("governs: ../", "governs: .").replace("### working agent", "### kb term"), encoding="utf-8"
    )
    (kb / "n.md").write_text("[k](glossary.md#kb-term) [w](../docs/glossary.md#working-agent)\n", encoding="utf-8")
    rc = grt.main([str(tmp_path)])
    out = capsys.readouterr().out
    assert rc == 1  # docs/d.md -> kb glossary is out of scope (kb governs only kb/)
    assert "Glossaries: 2" in out
    assert "#kb-term  [out-of-scope]" in out
    assert "n.md:1  [resolved]" in out  # the in-scope reference is tagged under the failing term
    assert root.exists()


def test_glossary_flag_narrows_the_report(tmp_path: Path) -> None:
    root = make_tree(tmp_path, GLOSSARY, {"d.md": "[a](glossary.md#working-agent) [m](../other/glossary.md#x)\n"})
    rc, data = run_json(tmp_path, root)  # run_json passes --glossary docs/glossary.md
    assert rc == 0  # the dangling ../other/glossary.md link is outside the filter
    assert list(data["glossaries"]) == [str(root / "glossary.md")]
    assert data["glossary"] == str(root / "glossary.md")
    out = tmp_path / "all.json"
    assert grt.main([str(root), "--quiet", "--json", str(out)]) == 1  # no filter: everything is checked
    assert json.loads(out.read_text(encoding="utf-8"))["summary"]["glossaries"] == 2


def test_repo_root_override_bounds_scope(tmp_path: Path) -> None:
    # Without a .git the scope cannot be bounded (invalid-scope); --repo-root supplies the bound.
    root = tmp_path / "loose" / "docs"
    root.mkdir(parents=True)
    (root / "glossary.md").write_text(GLOSSARY, encoding="utf-8")
    (root / "d.md").write_text("[a](glossary.md#working-agent)\n", encoding="utf-8")
    if grt.scope.find_repo_root(root) is None:
        assert grt.main([str(root), "--quiet"]) == 1
    assert grt.main([str(root), "--repo-root", str(tmp_path / "loose"), "--quiet"]) == 0
    assert grt.main([str(root), "--repo-root", str(tmp_path / "nope"), "--quiet"]) == 2


# --------------------------------------------------------------------------- #
# v4 — imports: who may link (4b) and moved-term hints (4c)                    #
# --------------------------------------------------------------------------- #


def importing(definitions: str, *import_lines: str, governs: str = ".") -> str:
    lines = "".join(f"{ln}\n" for ln in import_lines)
    return (
        "---\nid: glossary\n---\n\n# Glossary\n\n## Governance\n\n"
        f"```glossary\ngoverns: {governs}\n{lines}```\n\n## Definitions\n\n{definitions}\n"
    )


def import_repo(tmp_path: Path, files: dict[str, str]) -> Path:
    (tmp_path / ".git").mkdir(parents=True, exist_ok=True)
    for rel, text in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return tmp_path


def scan(tmp_path: Path, root: Path, *flags: str) -> tuple[int, dict]:
    out = tmp_path / f"out-{len(list(tmp_path.glob('out-*.json')))}.json"
    rc = grt.main([str(root), "--quiet", "--json", str(out), *flags])
    return rc, json.loads(out.read_text(encoding="utf-8"))


ENTRY = importing("### alpha\nFirst.\n", "imports: shared/glossary.md", governs="../")
SHARED = importing("### beta\nSecond.\n", "imports: deep/glossary.md")  # governs only its own directory
DEEP = importing("### gamma\nThird.\n")


def composed_tree(tmp_path: Path, extra: dict[str, str]) -> Path:
    files = {
        "docs/glossary.md": ENTRY,
        "docs/shared/glossary.md": SHARED,
        "docs/shared/deep/glossary.md": DEEP,
    }
    return import_repo(tmp_path, {**files, **extra})


def test_document_may_link_to_a_glossary_its_governing_glossary_imports(tmp_path: Path) -> None:
    # Load-bearing: a shared glossary governs only `.`; the importer lets the project link to it.
    repo = composed_tree(
        tmp_path,
        {"docs/guide.md": "[b](shared/glossary.md#beta) and [g](shared/deep/glossary.md#gamma)\n"},
    )
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 0
    assert T(data, "beta")["status"] == "resolved"
    assert T(data, "gamma")["status"] == "resolved"  # transitive import
    shared = next(v for k, v in data["glossaries"].items() if k.endswith("docs/shared/glossary.md"))
    assert shared["governs"] == "." and len(shared["imports"]) == 1


def test_without_the_import_the_same_link_is_out_of_scope(tmp_path: Path) -> None:
    repo = composed_tree(tmp_path, {"docs/guide.md": "[b](shared/glossary.md#beta)\n"})
    (repo / "docs/glossary.md").write_text(importing("### alpha\nFirst.\n", governs="../"), encoding="utf-8")
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 1 and T(data, "beta")["status"] == "out-of-scope"


def test_importer_must_govern_the_linking_document(tmp_path: Path) -> None:
    repo = composed_tree(tmp_path, {"other/page.md": "[b](../docs/shared/glossary.md#beta)\n"})
    # The entry glossary governs only docs/ here, so other/page.md is governed by nothing that imports shared.
    (repo / "docs/glossary.md").write_text(
        importing("### alpha\nFirst.\n", "imports: shared/glossary.md", governs="."), encoding="utf-8"
    )
    rc, data = scan(tmp_path, repo / "other")
    assert rc == 1 and T(data, "beta")["status"] == "out-of-scope"


def test_importing_glossary_outside_the_scanned_root_is_found(tmp_path: Path) -> None:
    # The scan covers src/ only; docs/glossary.md (which governs the repository and imports
    # shared) is neither scanned nor linked, and is found by the repository walk.
    repo = composed_tree(tmp_path, {"src/README.md": "[b](../docs/shared/glossary.md#beta)\n"})
    rc, data = scan(tmp_path, repo / "src")
    assert rc == 0 and T(data, "beta")["status"] == "resolved"
    assert list(data["glossaries"]) == [str(repo / "docs/shared/glossary.md")]


def test_importing_glossary_in_a_dot_directory_is_not_a_candidate(tmp_path: Path) -> None:
    repo = import_repo(
        tmp_path,
        {
            ".hidden/glossary.md": importing("### alpha\nFirst.\n", "imports: ../shared/glossary.md", governs="../"),
            "shared/glossary.md": importing("### beta\nSecond.\n"),
            "src/README.md": "[b](../shared/glossary.md#beta)\n",
        },
    )
    rc, data = scan(tmp_path, repo / "src")
    assert rc == 1 and T(data, "beta")["status"] == "out-of-scope"


def test_entry_glossary_may_link_to_its_own_imports(tmp_path: Path) -> None:
    entry = importing("### alpha\nSee [beta](shared/glossary.md#beta).\n", "imports: shared/glossary.md", governs=".")
    repo = composed_tree(tmp_path, {})
    (repo / "docs/glossary.md").write_text(entry, encoding="utf-8")
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 0 and T(data, "beta")["status"] == "resolved"


def test_moved_term_is_unresolved_with_a_hint(tmp_path: Path, capsys) -> None:
    # Load-bearing: after a term moves into an import, gather names the file to repoint to.
    repo = composed_tree(
        tmp_path, {"docs/guide.md": "[b](glossary.md#beta) [g](glossary.md#gamma) [x](glossary.md#nope)\n"}
    )
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 1
    beta, gamma, nope = T(data, "beta"), T(data, "gamma"), T(data, "nope")
    assert beta["status"] == gamma["status"] == nope["status"] == "unresolved-anchor"
    assert beta["references"][0]["hint"] == f"defined in {repo / 'docs/shared/glossary.md'}"
    assert gamma["references"][0]["hint"] == f"defined in {repo / 'docs/shared/deep/glossary.md'}"
    assert nope["references"][0]["hint"] is None
    assert grt.main([str(repo / "docs"), "--failures"]) == 1
    out = capsys.readouterr().out
    assert f"[unresolved-anchor; defined in {repo / 'docs/shared/glossary.md'}]" in out
    assert "(4 anchors; imports 2 glossaries)" in out


def test_import_cycle_does_not_hang_the_resolver(tmp_path: Path) -> None:
    repo = composed_tree(tmp_path, {"docs/guide.md": "[b](shared/glossary.md#beta)\n"})
    (repo / "docs/shared/deep/glossary.md").write_text(
        importing("### gamma\nThird.\n", "imports: ../../glossary.md"), encoding="utf-8"
    )
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 0 and T(data, "beta")["status"] == "resolved"


def test_importer_without_a_valid_governs_is_not_a_candidate(tmp_path: Path) -> None:
    # 4b: only a glossary with a valid scope that governs the linking file extends who may link.
    guide = {"docs/guide.md": "[b](shared/glossary.md#beta)\n"}
    absent = ENTRY.replace("governs: ../\n", "")
    escape = ENTRY.replace("governs: ../", "governs: ../../../")
    for name, entry in {"absent": absent, "escape": escape}.items():
        base = tmp_path / name
        base.mkdir()
        repo = composed_tree(base, guide)
        (repo / "docs/glossary.md").write_text(entry, encoding="utf-8")
        rc, data = scan(base, repo / "docs")
        assert rc == 1 and T(data, "beta")["status"] == "out-of-scope", name


def test_intermediate_import_needs_no_governs_of_its_own(tmp_path: Path) -> None:
    # 4b: the governing importer conveys the right for its whole import closure; the glossary
    # in between (shared, which governs only its own directory) does not have to govern the doc.
    repo = composed_tree(tmp_path, {"docs/guide.md": "[g](shared/deep/glossary.md#gamma)\n"})
    (repo / "docs/shared/glossary.md").write_text(SHARED.replace("governs: .\n", ""), encoding="utf-8")
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 0 and T(data, "gamma")["status"] == "resolved"


def test_no_repository_root_then_repo_root_flag(tmp_path: Path) -> None:
    (tmp_path / "r").mkdir()
    repo = composed_tree(tmp_path / "r", {"docs/guide.md": "[b](shared/glossary.md#beta)\n"})
    (repo / ".git").rmdir()
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 1 and T(data, "beta")["status"] == "invalid-scope"  # no root: decided before 4b
    rc, data = scan(tmp_path, repo / "docs", "--repo-root", str(repo))
    assert rc == 0 and T(data, "beta")["status"] == "resolved"  # 4b walks the named root


def test_repository_walk_only_runs_when_a_link_is_out_of_scope(tmp_path: Path, monkeypatch) -> None:
    # Capability boundary: a tree whose links are all in scope never triggers the 4b walk.
    def boom(*_a: object, **_k: object) -> list:
        raise AssertionError("the repository was walked with nothing out of scope")

    repo = composed_tree(tmp_path, {"docs/guide.md": "[a](glossary.md#alpha)\n"})
    monkeypatch.setattr(grt, "_importing_scopes", boom)
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 0 and T(data, "alpha")["status"] == "resolved"


def test_walk_passes_over_unreadable_and_symlinked_out_glossaries(tmp_path: Path, capsys) -> None:
    # Capability boundary: the 4b walk opens only real files named glossary.md inside the root.
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "glossary.md").write_text(ENTRY, encoding="utf-8")
    (outside / "notes.md").write_text(ENTRY, encoding="utf-8")
    (tmp_path / "r").mkdir()
    repo = composed_tree(tmp_path / "r", {"docs/guide.md": "[b](shared/glossary.md#beta)\n"})
    (repo / "vendor").mkdir()
    (repo / "vendor/glossary.md").write_bytes(b"\xff\xfe not utf-8")
    (repo / "out").mkdir()
    (repo / "out/glossary.md").symlink_to(outside / "glossary.md")
    (repo / "renamed").mkdir()
    (repo / "renamed/glossary.md").symlink_to(outside / "notes.md")
    out = tmp_path / "walk.json"
    rc = grt.main([str(repo / "docs"), "--debug", "--json", str(out)])  # --quiet would silence --debug
    err = capsys.readouterr().err
    data = json.loads(out.read_text(encoding="utf-8"))
    assert rc == 0 and T(data, "beta")["status"] == "resolved"
    assert err.count("importing-glossary walk: skip") == 2
    assert str(repo / "out/glossary.md") in err and str(repo / "renamed/glossary.md") in err


def test_reference_lines_count_as_sed_counts_them(tmp_path: Path) -> None:
    # A form feed or U+2028 inside a line is not a line break: the reference is on line 2.
    repo = composed_tree(tmp_path, {"docs/guide.md": "one\x0cstill one\u2028still one\n[a](glossary.md#alpha)\n"})
    _rc, data = scan(tmp_path, repo / "docs")
    assert [r["line"] for r in T(data, "alpha")["references"]] == [2]


# --------------------------------------------------------------------------- #
# Second review round: symlinked link targets, the walk's name rule, bare CR   #
# --------------------------------------------------------------------------- #


def test_link_target_that_is_a_symlink_out_of_the_repository_is_not_opened(tmp_path: Path) -> None:
    # Capability boundary: a link's glossary.md is opened only when the file it leads to is
    # named glossary.md and lies inside the repository; its imports are then never loaded.
    other = import_repo(tmp_path / "other" / "x", {"notes.md": ENTRY, "shared/glossary.md": SHARED})
    (other / "shared/deep").mkdir()
    (other / "shared/deep/glossary.md").write_text(DEEP, encoding="utf-8")
    for name, target in {"renamed": other / "notes.md", "outside": other / "shared/glossary.md"}.items():
        repo = import_repo(tmp_path / name / "x", {"docs/guide.md": "[a](glossary.md#alpha) [b](glossary.md#beta)\n"})
        (repo / "docs/glossary.md").symlink_to(target)
        rc, data = scan(tmp_path / name, repo / "docs")
        (ginfo,) = data["glossaries"].values()
        assert rc == 1 and ginfo["exists"] and not ginfo["is_glossary"], name
        assert ginfo["anchor_count"] == 0 and ginfo["imports"] == [] and "symlink" in ginfo["error"], name
        assert {t["status"] for t in data["terms"].values()} == {"not-a-glossary"}, name


def test_link_target_symlinked_to_a_glossary_inside_the_repository_still_resolves(tmp_path: Path) -> None:
    repo = import_repo(
        tmp_path,
        {
            "shared/glossary.md": importing("### beta\nSecond.\n", governs="../"),
            "docs/guide.md": "[b](glossary.md#beta)\n",
        },
    )
    (repo / "docs/glossary.md").symlink_to(repo / "shared/glossary.md")
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 0 and T(data, "beta")["status"] == "resolved"


def test_walk_skips_a_symlink_inside_the_root_to_a_differently_named_file(tmp_path: Path, capsys) -> None:
    # The name rule on its own: the symlink's target is inside the repository, only its name is wrong.
    repo = composed_tree(tmp_path, {"docs/guide.md": "[b](shared/glossary.md#beta)\n", "notes.md": ENTRY})
    (repo / "renamed").mkdir()
    (repo / "renamed/glossary.md").symlink_to(repo / "notes.md")
    out = tmp_path / "walk.json"
    rc = grt.main([str(repo / "docs"), "--debug", "--json", str(out)])
    err = capsys.readouterr().err
    assert rc == 0
    assert err.count("importing-glossary walk: skip") == 1 and str(repo / "renamed/glossary.md") in err


def test_bare_carriage_return_in_a_document_is_not_a_line_break(tmp_path: Path) -> None:
    # The oracle is the file's bytes split at \n, which is how sed and grep -n count.
    repo = composed_tree(tmp_path, {})
    doc = repo / "docs/guide.md"
    doc.write_bytes(b"one\rstill one\r\ntwo\r\n[a](glossary.md#alpha)\r\n")
    expected = [i for i, ln in enumerate(doc.read_bytes().split(b"\n"), start=1) if b"#alpha" in ln]
    _rc, data = scan(tmp_path, repo / "docs")
    assert [r["line"] for r in T(data, "alpha")["references"]] == expected == [3]


def test_plain_glossary_outside_an_explicit_repo_root_is_still_invalid_scope(tmp_path: Path) -> None:
    # The symlink rule is for symlinks: an ordinary glossary outside --repo-root keeps its status.
    repo = import_repo(
        tmp_path,
        {
            "docs/glossary.md": importing("### alpha\nFirst.\n", governs="../"),
            "sub/guide.md": "[a](../docs/glossary.md#alpha)\n",
        },
    )
    rc, data = scan(tmp_path, repo / "sub", "--repo-root", str(repo / "sub"))
    (ginfo,) = data["glossaries"].values()
    assert rc == 1 and T(data, "alpha")["status"] == "invalid-scope"
    assert ginfo["is_glossary"] and "symlink" not in ginfo["error"]


# --------------------------------------------------------------------------- #
# v4 — `<name>_glossary.md` file names (behaviors 2, 2b, 4b)                   #
# --------------------------------------------------------------------------- #

STORE_ENTRY = importing("### alpha\nFirst.\n", "imports: glossary/payments_glossary.md", governs="../")
STORE_PAYMENTS = importing(
    "### pan\nSee [mti](iso8583_glossary.md#mti); not a [pan](payments_glossary.md#pan) alias.\n",
    "imports: iso8583_glossary.md",
)
STORE_ISO = importing("### mti\nThird.\n")


def store_tree(tmp_path: Path, extra: dict[str, str]) -> Path:
    """An entry glossary beside a `glossary/` directory that holds two imported glossaries."""
    files = {
        "docs/glossary.md": STORE_ENTRY,
        "docs/glossary/payments_glossary.md": STORE_PAYMENTS,
        "docs/glossary/iso8583_glossary.md": STORE_ISO,
    }
    return import_repo(tmp_path, {**files, **extra})


def test_named_glossaries_sharing_a_directory_are_linked_and_resolved(tmp_path: Path) -> None:
    # Behavior 2: the bare form (inside payments_glossary.md) and the path-prefixed form (from
    # guide.md) of a `<name>_glossary.md` link are both references, each to the file it names.
    repo = store_tree(
        tmp_path,
        {
            "docs/guide.md": "[a](glossary.md#alpha) [p](glossary/payments_glossary.md#pan) "
            "[m](./glossary/iso8583_glossary.md#mti)\n"
        },
    )
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 0
    assert sorted(Path(k).name for k in data["glossaries"]) == [
        "glossary.md",
        "iso8583_glossary.md",
        "payments_glossary.md",
    ]
    assert {t["status"] for t in data["terms"].values()} == {"resolved"}
    pan = next(v for k, v in data["terms"].items() if k.endswith("payments_glossary.md#pan"))
    assert sorted(Path(r["file"]).name for r in pan["references"]) == ["guide.md", "payments_glossary.md"]
    mti = next(v for k, v in data["terms"].items() if k.endswith("iso8583_glossary.md#mti"))
    assert mti["reference_count"] == 2  # guide.md, and the bare link inside payments_glossary.md


def test_moved_term_hint_names_the_named_glossary(tmp_path: Path) -> None:
    repo = store_tree(tmp_path, {"docs/guide.md": "[p](glossary.md#pan) [m](glossary.md#mti)\n"})
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 1
    entry = str(repo / "docs/glossary.md")
    pan, mti = data["terms"][f"{entry}#pan"], data["terms"][f"{entry}#mti"]
    assert pan["status"] == mti["status"] == "unresolved-anchor"
    assert pan["references"][0]["hint"] == f"defined in {repo / 'docs/glossary/payments_glossary.md'}"
    assert mti["references"][0]["hint"] == f"defined in {repo / 'docs/glossary/iso8583_glossary.md'}"


def test_slug_missing_from_a_named_glossary_is_unresolved(tmp_path: Path) -> None:
    repo = store_tree(tmp_path, {"docs/guide.md": "[x](glossary/payments_glossary.md#nope)\n"})
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 1 and T(data, "nope")["status"] == "unresolved-anchor"


def test_mistyped_path_to_a_named_glossary_is_missing_glossary(tmp_path: Path) -> None:
    # Load-bearing (2b): a path that names no file is still reported.
    repo = store_tree(tmp_path, {"docs/guide.md": "[p](glossary/paymets_glossary.md#pan)\n"})
    rc, data = scan(tmp_path, repo / "docs")
    missing = data["terms"][f"{repo / 'docs/glossary/paymets_glossary.md'}#pan"]
    assert rc == 1 and missing["status"] == "missing-glossary"


def test_existing_named_file_that_is_not_a_glossary_is_not_a_reference(tmp_path: Path, capsys) -> None:
    # Load-bearing (2b): a document that merely has such a name, and links into it, keep passing.
    repo = store_tree(
        tmp_path,
        {
            "docs/vgs_glossary.md": "# VGS glossary\n\n## PAN\nA source document, not a glossarian glossary.\n",
            "docs/notes.md": STORE_ISO,
            "docs/guide.md": "[x](vgs_glossary.md#pan) [y](vgs_glossary.md#nope) [z](../raw/raw_glossary.md#x) "
            "[s](link_glossary.md#mti)\n",
        },
    )
    (repo / "raw").mkdir()
    (repo / "raw/raw_glossary.md").write_bytes(b"\xff\xfe not utf-8")  # outside the scanned root
    (repo / "docs/link_glossary.md").symlink_to(repo / "docs/notes.md")  # leads to a file with another name
    out = tmp_path / "out.json"
    rc = grt.main([str(repo / "docs"), "--glossary", str(repo / "docs/vgs_glossary.md"), "--quiet"])
    assert rc == 0
    rc = grt.main([str(repo / "docs"), "--json", str(out), "--debug"])
    data = json.loads(out.read_text(encoding="utf-8"))
    assert rc == 0
    guide_refs = [k for k, v in data["terms"].items() if any(r["file"].endswith("guide.md") for r in v["references"])]
    assert guide_refs == []
    assert not any(k.endswith(("vgs_glossary.md", "raw_glossary.md", "link_glossary.md")) for k in data["glossaries"])
    err = capsys.readouterr().err
    assert err.count("not a reference:") == 4


def test_glossary_md_that_is_not_a_glossary_is_still_reported(tmp_path: Path) -> None:
    # 2b applies to `<name>_glossary.md` only: a link to `glossary.md` is always a reference.
    repo = import_repo(tmp_path, {"docs/glossary.md": "# Notes\n", "docs/guide.md": "[x](glossary.md#notes)\n"})
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 1 and T(data, "notes")["status"] == "not-a-glossary"


def test_names_that_are_not_glossary_file_names_are_not_matched(tmp_path: Path) -> None:
    # Behavior 2: none of these is a reference; if one were, it would be `missing-glossary`.
    doc = (
        "[a](my-glossary.md#x) [b](_glossary.md#x) [c](sub/_glossary.md#x) [d](myglossary.md#x)\n"
        "[e](payments_glossary.md.bak#x) [f](payments_glossary.mdx#x) [g](payments.glossary.md#x)\n"
    )
    repo = store_tree(tmp_path, {"docs/guide.md": doc})
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 0
    assert not any(any(r["file"].endswith("guide.md") for r in v["references"]) for v in data["terms"].values())


def test_named_glossary_reference_keeps_its_whole_file_name(tmp_path: Path) -> None:
    # The name runs back to the last `/`: `a.b-c_glossary.md` is one file name, not `c_glossary.md`.
    repo = import_repo(
        tmp_path,
        {
            "docs/a.b-c_glossary.md": importing("### alpha\nFirst.\n"),
            "docs/guide.md": "see (a.b-c_glossary.md#alpha) and <./a.b-c_glossary.md#alpha>\n",
        },
    )
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 0
    (key,) = data["terms"]
    assert key.endswith("docs/a.b-c_glossary.md#alpha")


def test_walk_finds_an_importing_glossary_with_a_name(tmp_path: Path) -> None:
    # Behavior 4b: the glossary that governs kb/ and imports the shared one is topics_glossary.md.
    files = {
        "kb/topics_glossary.md": importing("### alpha\nFirst.\n", "imports: ../shared/iso8583_glossary.md"),
        "shared/iso8583_glossary.md": STORE_ISO,
        "kb/note.md": "[m](../shared/iso8583_glossary.md#mti)\n",
    }
    repo = import_repo(tmp_path / "with", files)
    rc, data = scan(tmp_path / "with", repo / "kb")
    assert rc == 0 and T(data, "mti")["status"] == "resolved"
    files["kb/topics_glossary.md"] = importing("### alpha\nFirst.\n")  # the same tree without the import
    repo = import_repo(tmp_path / "without", files)
    rc, data = scan(tmp_path / "without", repo / "kb")
    assert rc == 1 and T(data, "mti")["status"] == "out-of-scope"


def test_glossary_flag_narrows_to_a_named_glossary(tmp_path: Path) -> None:
    repo = store_tree(tmp_path, {"docs/guide.md": "[a](glossary.md#alpha) [p](glossary/payments_glossary.md#pan)\n"})
    rc, data = scan(tmp_path, repo / "docs", "--glossary", str(repo / "docs/glossary/payments_glossary.md"))
    assert rc == 0
    assert [Path(k).name for k in data["glossaries"]] == ["payments_glossary.md"]
    assert all(k.endswith("#pan") for k in data["terms"])


# --------------------------------------------------------------------------- #
# v4 — behavior 2b: when a `<name>_glossary.md` link is not a reference        #
# --------------------------------------------------------------------------- #

NAMED = importing("### alpha\nFirst.\n", governs="../")  # a glossary that governs the repository


def refs_from(data: dict, doc_name: str) -> list[str]:
    """The term keys that have a reference from the file called `doc_name`."""
    return [k for k, v in data["terms"].items() if any(Path(r["file"]).name == doc_name for r in v["references"])]


def test_named_link_out_of_the_repository_is_never_opened(tmp_path: Path, monkeypatch) -> None:
    # Capability boundary: a `<name>_glossary.md` link is followed only inside the linking
    # file's repository, whether it leaves by `..`, by a symlinked directory, or by a symlink.
    # Only scan/ is scanned, so the scan itself reads nothing but guide.md.
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret_glossary.md").write_text(NAMED, encoding="utf-8")
    repo = import_repo(
        tmp_path / "repo",
        {
            "scan/guide.md": "[a](../../outside/secret_glossary.md#alpha) [b](../links/ext/secret_glossary.md#alpha) "
            "[c](../links/s_glossary.md#alpha) [d](../../outside/nope_glossary.md#alpha)\n"
        },
    )
    (repo / "links").mkdir()
    (repo / "links/ext").symlink_to(outside, target_is_directory=True)
    (repo / "links/s_glossary.md").symlink_to(outside / "secret_glossary.md")
    opened: list[Path] = []
    real_read = Path.read_text

    def spy(self: Path, *a: object, **k: object) -> str:
        opened.append(self.resolve())
        return real_read(self, *a, **k)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "read_text", spy)
    out = tmp_path / "out.json"
    rc = grt.main([str(repo / "scan"), "--quiet", "--json", str(out)])
    monkeypatch.undo()
    data = json.loads(out.read_text(encoding="utf-8"))
    assert rc == 0 and data["terms"] == {} and data["glossaries"] == {}
    assert opened == [(repo / "scan/guide.md").resolve()]


def test_named_link_with_no_repository_root_is_not_a_reference_until_one_is_given(tmp_path: Path) -> None:
    docs = tmp_path / "plain" / "docs"  # no `.git` anywhere above
    docs.mkdir(parents=True)
    (docs / "kb_glossary.md").write_text(importing("### alpha\nFirst.\n"), encoding="utf-8")
    (docs / "guide.md").write_text("[a](kb_glossary.md#alpha) [x](kb_glossary.md#nope)\n", encoding="utf-8")
    rc, data = scan(tmp_path, docs)
    assert rc == 0 and data["terms"] == {}
    rc, data = scan(tmp_path, docs, "--repo-root", str(tmp_path / "plain"))
    assert rc == 1
    assert T(data, "alpha")["status"] == "resolved" and T(data, "nope")["status"] == "unresolved-anchor"


def test_url_to_a_named_glossary_is_not_a_reference(tmp_path: Path) -> None:
    repo = store_tree(
        tmp_path,
        {
            "docs/guide.md": "[r](https://github.com/acme/other/blob/main/docs/api_glossary.md#rate-limit) "
            "<http://example.test/payments_glossary.md#pan>\n"
        },
    )
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 0 and refs_from(data, "guide.md") == []


def test_named_file_that_declares_no_governs_is_not_a_reference(tmp_path: Path) -> None:
    # Load-bearing (2b): a glossary in an earlier format that happens to have such a name
    # (`id: glossary`, no `governs`) is left alone, where a `glossary.md` would be `invalid-scope`.
    legacy = (
        "---\nid: glossary\n---\n\n# Glossary\n\n## Governance\n\nProse only.\n\n## Definitions\n\n### alpha\nFirst.\n"
    )
    repo = import_repo(
        tmp_path, {"docs/legacy_glossary.md": legacy, "docs/guide.md": "[a](legacy_glossary.md#alpha)\n"}
    )
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 0 and data["terms"] == {} and data["glossaries"] == {}
    (repo / "docs/glossary.md").write_text(legacy, encoding="utf-8")
    (repo / "docs/guide.md").write_text("[a](glossary.md#alpha)\n", encoding="utf-8")
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 1 and T(data, "alpha")["status"] == "invalid-scope"


def test_named_glossary_is_held_to_its_scope(tmp_path: Path) -> None:
    # A `<name>_glossary.md` that is a glossary with `governs` is checked like any other.
    repo = import_repo(
        tmp_path,
        {
            "kb/kb_glossary.md": importing("### alpha\nFirst.\n"),  # governs kb/ only
            "docs/guide.md": "[a](../kb/kb_glossary.md#alpha)\n",
            "kb/unsafe_glossary.md": importing("### beta\nSecond.\n", governs="../../.."),
            "kb/note.md": "[b](unsafe_glossary.md#beta)\n",
        },
    )
    rc, data = scan(tmp_path, repo)
    assert rc == 1
    assert T(data, "alpha")["status"] == "out-of-scope"
    assert T(data, "beta")["status"] == "invalid-scope"


def test_nul_in_a_document_line_is_not_a_crash(tmp_path: Path) -> None:
    # NUL ends a link's path and fragment, so no path holding one reaches the filesystem.
    repo = store_tree(tmp_path, {"docs/guide.md": "x \x00_glossary.md#a and [a](glossary.md#alpha\x00junk)\n"})
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 0 and refs_from(data, "guide.md") == [f"{repo / 'docs/glossary.md'}#alpha"]


@pytest.mark.parametrize("order", ["named-first", "plain-first"])
def test_one_file_reached_by_both_kinds_of_name_does_not_depend_on_link_order(tmp_path: Path, order: str) -> None:
    # docs/d/glossary.md is a symlink to docs/notes_glossary.md, which is not a glossary.
    links = ["[n](notes_glossary.md#alpha)", "[g](d/glossary.md#alpha)"]
    if order == "plain-first":
        links.reverse()
    repo = import_repo(tmp_path, {"docs/notes_glossary.md": "# Notes\n\n## alpha\n", "docs/guide.md": " ".join(links)})
    (repo / "docs/d").mkdir()
    (repo / "docs/d/glossary.md").symlink_to(repo / "docs/notes_glossary.md")
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 1
    (finding,) = [v for v in data["terms"].values() if any(r["file"].endswith("guide.md") for r in v["references"])]
    assert finding["status"] == "not-a-glossary" and finding["reference_count"] == 1  # the `glossary.md` link only


@pytest.mark.parametrize("order", ["named-first", "plain-first"])
def test_unreadable_file_reached_by_a_glossary_md_link_is_exit_2_in_either_order(tmp_path: Path, order: str) -> None:
    # Behavior 8: a linked `glossary.md` that cannot be decoded ends the run, wherever its link stands.
    links = ["[n](../raw/bin_glossary.md#a)", "[g](../raw/d/glossary.md#a)"]
    if order == "plain-first":
        links.reverse()
    repo = import_repo(tmp_path, {"docs/guide.md": " ".join(links)})
    (repo / "raw/d").mkdir(parents=True)
    (repo / "raw/bin_glossary.md").write_bytes(b"\xff\xfe not utf-8")
    (repo / "raw/d/glossary.md").symlink_to(repo / "raw/bin_glossary.md")
    assert grt.main([str(repo / "docs"), "--quiet"]) == 2


def test_unreadable_glossary_md_is_exit_2_and_unreadable_named_file_is_not(tmp_path: Path) -> None:
    repo = import_repo(tmp_path, {"docs/guide.md": "[g](../raw/glossary.md#a)\n", "docs/other.md": "text\n"})
    (repo / "raw").mkdir()
    (repo / "raw/glossary.md").write_bytes(b"\xff\xfe not utf-8")
    assert grt.main([str(repo / "docs"), "--quiet"]) == 2
    (repo / "raw/glossary.md").rename(repo / "raw/bin_glossary.md")
    (repo / "docs/guide.md").write_text("[g](../raw/bin_glossary.md#a)\n", encoding="utf-8")
    assert grt.main([str(repo / "docs"), "--quiet"]) == 0


def test_named_link_in_another_letter_case_is_missing_glossary(tmp_path: Path, monkeypatch) -> None:
    # GitHub is case-sensitive: a link that only a case-insensitive filesystem resolves is
    # broken. The directory listing is the stored spelling (replaced here, so the test runs on
    # any filesystem).
    repo = import_repo(
        tmp_path,
        {"docs/pay_glossary.md": importing("### alpha\nFirst.\n"), "docs/guide.md": "[a](pay_glossary.md#alpha)\n"},
    )
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 0
    monkeypatch.setattr(grt.os, "listdir", lambda _d: ["Pay_glossary.md", "guide.md"])
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 1 and T(data, "alpha")["status"] == "missing-glossary"


def test_named_link_forms_without_a_separator_before_the_name(tmp_path: Path) -> None:
    # The name starts where its run of name characters starts, so punctuation before it is
    # not taken into the file name; a placeholder with no name before `_` is not a link.
    doc = (
        "[r]:pay_glossary.md#alpha\n**pay_glossary.md#alpha and href=pay_glossary.md#alpha\n"
        "{name}_glossary.md#x *_glossary.md#slug <name>_glossary.md#slug\n"
    )
    repo = import_repo(tmp_path, {"docs/pay_glossary.md": importing("### alpha\nFirst.\n"), "docs/guide.md": doc})
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 0
    (key,) = data["terms"]
    assert key.endswith("docs/pay_glossary.md#alpha") and data["terms"][key]["reference_count"] == 2


# --------------------------------------------------------------------------- #
# v4 — symlinks, link order, and what may precede a `<name>_glossary.md` link  #
# --------------------------------------------------------------------------- #


def test_glossary_md_through_a_symlinked_directory_out_of_the_repository_is_not_opened(
    tmp_path: Path, monkeypatch
) -> None:
    # Capability boundary (behavior 4): the rule for a symlinked file holds for a symlinked
    # directory too, and the root is the linking file's, so another repository does not qualify.
    other = import_repo(
        tmp_path / "other",
        {
            "kb/glossary.md": importing("### alpha\nFirst.\n", "imports: more_glossary.md"),
            "kb/more_glossary.md": importing("### beta\nSecond.\n"),
        },
    )
    repo = import_repo(tmp_path / "repo", {"scan/guide.md": "[a](../links/ext/glossary.md#alpha)\n"})
    (repo / "links").mkdir()
    (repo / "links/ext").symlink_to(other / "kb", target_is_directory=True)
    opened: list[Path] = []
    real_read = Path.read_text

    def spy(self: Path, *a: object, **k: object) -> str:
        opened.append(self.resolve())
        return real_read(self, *a, **k)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "read_text", spy)
    out = tmp_path / "out.json"
    rc = grt.main([str(repo / "scan"), "--quiet", "--json", str(out)])
    monkeypatch.undo()
    data = json.loads(out.read_text(encoding="utf-8"))
    assert rc == 1 and T(data, "alpha")["status"] == "not-a-glossary"
    (ginfo,) = data["glossaries"].values()
    assert "symlink" in ginfo["error"] and ginfo["imports"] == []
    assert opened == [(repo / "scan/guide.md").resolve()]


def test_symlinked_glossary_md_with_no_repository_root_is_checked_by_name_only(tmp_path: Path) -> None:
    # Behavior 4: with no root there is nothing to be outside of; the file is opened and the
    # reference fails on its scope, as it did before symlinks were restricted.
    base = tmp_path / "plain"
    (base / "docs").mkdir(parents=True)
    (base / "shared").mkdir()
    (base / "shared/glossary.md").write_text(importing("### alpha\nFirst.\n"), encoding="utf-8")
    (base / "docs/glossary.md").symlink_to(base / "shared/glossary.md")
    (base / "docs/guide.md").write_text("[a](glossary.md#alpha)\n", encoding="utf-8")
    rc, data = scan(tmp_path, base / "docs")
    assert rc == 1 and T(data, "alpha")["status"] == "invalid-scope"


@pytest.mark.parametrize("order", ["named-first", "plain-first"])
def test_symlink_out_of_a_nested_repository_is_judged_per_written_path(tmp_path: Path, order: str) -> None:
    # sub/ is a repository of its own; sub/glossary.md is a symlink to ../x_glossary.md, outside
    # it. From sub/, the plain link is refused; the named link, written as the file's own path,
    # is fine. Neither result depends on which link comes first.
    links = ["[n](../x_glossary.md#alpha)", "[p](glossary.md#alpha)"]
    if order == "plain-first":
        links.reverse()
    repo = import_repo(tmp_path, {"x_glossary.md": importing("### alpha\nFirst.\n"), "sub/note.md": " ".join(links)})
    (repo / "sub/.git").write_text("gitdir: elsewhere\n", encoding="utf-8")
    (repo / "sub/glossary.md").symlink_to(repo / "x_glossary.md")
    rc, data = scan(tmp_path, repo / "sub", "--glossary", str(repo / "x_glossary.md"))
    statuses = {Path(k.split("#")[0]).name: v["status"] for k, v in data["terms"].items()}
    assert rc == 1 and statuses == {"glossary.md": "not-a-glossary"}  # the named link leaves sub/: no reference
    rc, data = scan(tmp_path, repo / "sub", "--glossary", str(repo / "x_glossary.md"), "--repo-root", str(repo))
    statuses = {Path(k.split("#")[0]).name: v["status"] for k, v in data["terms"].items()}
    assert rc == 0 and list(statuses.values()) == ["resolved"]  # one glossary, reached by two paths


@pytest.mark.parametrize("order", ["named-first", "plain-first"])
def test_misspelled_named_link_does_not_taint_the_glossary_md_link_to_the_same_file(
    tmp_path: Path, monkeypatch, order: str
) -> None:
    # docs/alias_glossary.md is a symlink to docs/glossary.md and is stored as Alias_glossary.md
    # (the listing is replaced, so this runs on any filesystem).
    links = ["[n](alias_glossary.md#alpha)", "[p](glossary.md#alpha)"]
    if order == "plain-first":
        links.reverse()
    repo = import_repo(
        tmp_path, {"docs/glossary.md": importing("### alpha\nFirst.\n"), "docs/guide.md": " ".join(links)}
    )
    (repo / "docs/alias_glossary.md").symlink_to(repo / "docs/glossary.md")
    monkeypatch.setattr(grt.os, "listdir", lambda _d: ["Alias_glossary.md", "glossary.md", "guide.md"])
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 1
    by_name = {Path(k.split("#")[0]).name: v["status"] for k, v in data["terms"].items()}
    assert by_name == {"alias_glossary.md": "missing-glossary", "glossary.md": "resolved"}


def test_two_written_paths_that_open_one_file_are_one_glossary(tmp_path: Path) -> None:
    repo = import_repo(
        tmp_path,
        {
            "docs/glossary.md": importing("### alpha\nFirst.\n", governs="../"),
            "docs/sub/guide.md": "[a](../glossary.md#alpha) [b](glossary.md#alpha)\n",
        },
    )
    (repo / "docs/sub/glossary.md").symlink_to(repo / "docs/glossary.md")
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 0 and len(data["glossaries"]) == 1 and len(data["terms"]) == 1


def test_directory_listing_decides_spelling_for_named_links_only(tmp_path: Path, monkeypatch) -> None:
    repo = import_repo(
        tmp_path,
        {
            "docs/glossary.md": importing("### alpha\nFirst.\n"),
            "docs/pay_glossary.md": importing("### beta\nSecond.\n"),
            "docs/guide.md": "[a](glossary.md#alpha) [b](pay_glossary.md#beta)\n",
        },
    )

    def refuse(_d: object) -> list[str]:
        raise PermissionError("no listing")

    monkeypatch.setattr(grt.os, "listdir", refuse)  # a directory that cannot be listed blocks nothing
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 0 and len(data["terms"]) == 2
    monkeypatch.setattr(grt.os, "listdir", lambda _d: ["GLOSSARY.MD", "PAY_GLOSSARY.MD"])
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 1
    assert T(data, "alpha")["status"] == "resolved"  # a `glossary.md` link's letter case is not checked
    assert T(data, "beta")["status"] == "missing-glossary"


def test_url_rule_applies_to_named_links_only(tmp_path: Path) -> None:
    repo = store_tree(
        tmp_path,
        {"docs/guide.md": "<https://example.test/glossary.md#alpha> <ftp://example.test/api_glossary.md#limit>\n"},
    )
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 1
    assert [v["status"] for v in data["terms"].values() if v["slug"] == "alpha"] == ["missing-glossary"]
    assert not any(v["slug"] == "limit" for v in data["terms"].values())


def test_named_match_that_is_the_tail_of_a_longer_path_is_not_a_reference(tmp_path: Path) -> None:
    doc = (
        "<https://h.example/page#sec/api_glossary.md#rate-limit> [x](dir/a%20b_glossary.md#y)\n"
        "[z](a+b_glossary.md#y) [w](x%00/b_glossary.md#y)\n"
    )
    repo = store_tree(tmp_path, {"docs/guide.md": doc})
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 0 and refs_from(data, "guide.md") == []


def test_named_link_through_a_percent_encoded_directory(tmp_path: Path) -> None:
    repo = import_repo(
        tmp_path,
        {
            "docs/my dir/pay_glossary.md": importing("### alpha\nFirst.\n", governs="../"),
            "docs/guide.md": "[a](my%20dir/pay_glossary.md#alpha)\n",
        },
    )
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 0 and T(data, "alpha")["status"] == "resolved"


# --------------------------------------------------------------------------- #
# v4 — the symlink rule looks only at symlinks the link's own path descends     #
# through; what may precede a named link; percent-decoding                     #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("outer_name", ["a.md", "z.md"])
def test_symlink_held_by_a_nested_repository_is_refused_for_every_linking_file(tmp_path: Path, outer_name: str) -> None:
    # repo/sub is a repository of its own and holds `link` → repo/shared. The symlink leads out
    # of the repository that holds it, so no link through it is followed, from inside sub/ or
    # from outside, whichever file is scanned first.
    repo = import_repo(
        tmp_path,
        {
            "shared/glossary.md": importing("### alpha\nFirst.\n", governs="../"),
            "sub/b.md": "[i](link/glossary.md#alpha)\n",
            outer_name: "[o](sub/link/glossary.md#alpha)\n",
        },
    )
    (repo / "sub/.git").write_text("gitdir: elsewhere\n", encoding="utf-8")
    (repo / "sub/link").symlink_to(repo / "shared", target_is_directory=True)
    rc, data = scan(tmp_path, repo)
    assert rc == 1
    (finding,) = data["terms"].values()
    assert finding["status"] == "not-a-glossary" and finding["reference_count"] == 2
    assert {r["status"] for r in finding["references"]} == {"not-a-glossary"}


def test_tree_reached_through_a_symlink_is_scanned_like_the_tree_itself(tmp_path: Path) -> None:
    # A symlink above the linking file (the checkout's own path) is not a symlink the link
    # descends through: a document in a nested repository still links to the outer glossary.
    repo = import_repo(
        tmp_path / "real",
        {
            "docs/glossary.md": importing("### alpha\nFirst.\n", governs="../"),
            "vendor/sub/README.md": "[t](../../docs/glossary.md#alpha)\n",
        },
    )
    (repo / "vendor/sub/.git").write_text("gitdir: elsewhere\n", encoding="utf-8")
    (tmp_path / "alias").symlink_to(repo, target_is_directory=True)
    for root in (repo / "vendor", tmp_path / "alias" / "vendor"):
        rc, data = scan(tmp_path, root)
        assert rc == 0 and T(data, "alpha")["status"] == "resolved", root


def test_directory_reached_through_a_symlink_out_of_the_repository_is_not_listed(tmp_path: Path, monkeypatch) -> None:
    # docs/ext leads outside; outside/back_glossary.md leads back to a glossary in the repository.
    outside = tmp_path / "outside"
    outside.mkdir()
    repo = import_repo(
        tmp_path / "repo",
        {
            "docs/real_glossary.md": importing("### alpha\nFirst.\n"),
            "docs/guide.md": "[a](ext/back_glossary.md#alpha)\n",
        },
    )
    (repo / "docs/ext").symlink_to(outside, target_is_directory=True)
    (outside / "back_glossary.md").symlink_to(repo / "docs/real_glossary.md")
    listed: list[Path] = []
    real_listdir = os.listdir

    def spy(d: object = ".") -> list[str]:
        listed.append(Path(str(d)).resolve())
        return real_listdir(d)  # type: ignore[arg-type]

    monkeypatch.setattr(grt.os, "listdir", spy)
    rc, _data = scan(tmp_path, repo / "docs")
    monkeypatch.undo()
    assert rc == 0
    assert outside.resolve() not in listed


def test_named_link_out_of_the_repository_is_not_tested_for_existence(tmp_path: Path, monkeypatch) -> None:
    # Behavior 2b.2 is decided on the resolved path: the written path looks like it is inside.
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret_glossary.md").write_text(NAMED, encoding="utf-8")
    repo = import_repo(tmp_path / "repo", {"scan/guide.md": "[b](../links/ext/secret_glossary.md#alpha)\n"})
    (repo / "links").mkdir()
    (repo / "links/ext").symlink_to(outside, target_is_directory=True)
    probed: list[Path] = []
    real_is_file = Path.is_file

    def spy(self: Path, *a: object, **k: object) -> bool:
        probed.append(self.resolve())
        return real_is_file(self, *a, **k)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "is_file", spy)
    rc = grt.main([str(repo / "scan"), "--quiet"])
    monkeypatch.undo()
    assert rc == 0
    assert not any(p.is_relative_to(outside.resolve()) for p in probed), probed


def test_linking_files_own_repository_bounds_a_named_link(tmp_path: Path) -> None:
    # The root is the linking file's, not the scanned root's: from the nested repository sub/,
    # a named link to the outer repository's glossary is not a reference.
    repo = import_repo(
        tmp_path,
        {"x_glossary.md": importing("### alpha\nFirst.\n"), "sub/note.md": "[n](../x_glossary.md#alpha)\n"},
    )
    (repo / "sub/.git").write_text("gitdir: elsewhere\n", encoding="utf-8")
    rc, data = scan(tmp_path, repo)
    assert rc == 0 and data["terms"] == {}


@pytest.mark.parametrize("lead", [" ", "\t", "(", ")", "<", ">", "[", "]", '"', "'", "`", ":", "=", "*", "|"])
def test_named_link_may_follow(tmp_path: Path, lead: str) -> None:
    repo = import_repo(
        tmp_path,
        {"docs/pay_glossary.md": importing("### alpha\nFirst.\n"), "docs/guide.md": f"x{lead}pay_glossary.md#alpha\n"},
    )
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 0 and len(data["terms"]) == 1


@pytest.mark.parametrize("lead", [",", ";", "{", "}", "%", "+", "#", "&", "?", "!", "~", "@", "—"])
def test_named_link_may_not_follow(tmp_path: Path, lead: str) -> None:
    # After these the match is the tail of something longer; were it a reference it would be
    # `missing-glossary` (the file named here does not exist).
    repo = import_repo(tmp_path, {"docs/guide.md": f"x{lead}nope_glossary.md#alpha\n"})
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 0 and data["terms"] == {}


def test_named_link_at_the_start_of_a_line(tmp_path: Path) -> None:
    # The character before the match is only looked at when there is one.
    repo = import_repo(
        tmp_path,
        {"docs/pay_glossary.md": importing("### alpha\nFirst.\n"), "docs/guide.md": "pay_glossary.md#alpha x%\n"},
    )
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 0 and len(data["terms"]) == 1


def test_glossary_md_links_keep_the_released_matching(tmp_path: Path) -> None:
    # The starts-a-path rule and percent-decoding are for `<name>_glossary.md` links only.
    repo = import_repo(
        tmp_path,
        {
            "docs/glossary.md": importing("### alpha\nFirst.\n"),
            "docs/my dir/glossary.md": importing("### beta\nSecond.\n"),
            "docs/guide.md": "x+glossary.md#alpha and [b](my%20dir/glossary.md#beta)\n",
        },
    )
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 1
    assert T(data, "alpha")["status"] == "resolved"
    assert T(data, "beta")["status"] == "missing-glossary"  # the literal directory `my%20dir`


def test_control_characters_decoded_from_a_named_link_never_reach_the_report(tmp_path: Path, capsys) -> None:
    doc = "[a](x%0ay/pay_glossary.md#alpha) [b](%1b%5b31m/pay_glossary.md#alpha) [c](x%7f/pay_glossary.md#alpha)\n"
    repo = import_repo(tmp_path, {"docs/guide.md": doc})
    assert grt.main([str(repo / "docs"), "--debug"]) == 0
    cap = capsys.readouterr()
    assert "\x1b" not in cap.out + cap.err and "\x7f" not in cap.out + cap.err
    assert cap.err.count("not a reference:") == 3


# --------------------------------------------------------------------------- #
# v4 — the first symlink on a link's path decides; guard for named links only  #
# --------------------------------------------------------------------------- #


def _read_spy(monkeypatch) -> list[Path]:
    opened: list[Path] = []
    real_read = Path.read_text

    def spy(self: Path, *a: object, **k: object) -> str:
        opened.append(self.resolve())
        return real_read(self, *a, **k)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "read_text", spy)
    return opened


@pytest.mark.parametrize("root_form", ["absolute", "relative"])
def test_second_symlink_at_the_far_end_does_not_undo_the_first(tmp_path: Path, monkeypatch, root_form: str) -> None:
    # Capability boundary: docs/ext leads into another repository, where glossary.md is itself
    # a symlink. The file is held to the first symlink, the one this repository holds.
    other = import_repo(
        tmp_path / "other",
        {
            "kb/real_glossary.md": importing("### alpha\nFirst.\n", "imports: more_glossary.md"),
            "kb/more_glossary.md": importing("### beta\nSecond.\n"),
        },
    )
    (other / "kb/glossary.md").symlink_to(other / "kb/real_glossary.md")
    repo = import_repo(tmp_path / "repo", {"scan/guide.md": "[a](../links/ext/glossary.md#alpha)\n"})
    (repo / "links").mkdir()
    (repo / "links/ext").symlink_to(other / "kb", target_is_directory=True)
    monkeypatch.chdir(repo)
    opened = _read_spy(monkeypatch)
    out = tmp_path / "out.json"
    rc = grt.main(["scan" if root_form == "relative" else str(repo / "scan"), "--quiet", "--json", str(out)])
    monkeypatch.undo()
    data = json.loads(out.read_text(encoding="utf-8"))
    assert rc == 1 and T(data, "alpha")["status"] == "not-a-glossary"
    assert opened == [(repo / "scan/guide.md").resolve()]


def test_alias_inside_another_repository_is_not_a_symlink_the_link_descends_through(tmp_path: Path) -> None:
    # outer/ is a repository that holds `alias` → the real checkout. Scanning through the alias,
    # the alias is above the linking file, so the link is followed as if scanned in place.
    real = import_repo(
        tmp_path / "real",
        {
            "docs/glossary.md": importing("### alpha\nFirst.\n", governs="../"),
            "vendor/sub/README.md": "[t](../../docs/glossary.md#alpha)\n",
        },
    )
    (real / "vendor/sub/.git").write_text("gitdir: elsewhere\n", encoding="utf-8")
    outer = import_repo(tmp_path / "outer", {})
    (outer / "alias").symlink_to(real, target_is_directory=True)
    rc, data = scan(tmp_path, outer / "alias" / "vendor")
    assert rc == 0 and T(data, "alpha")["status"] == "resolved"


def test_directory_outside_the_repository_is_not_listed_with_an_explicit_root(tmp_path: Path, monkeypatch) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    repo = import_repo(
        tmp_path / "repo",
        {
            "docs/real_glossary.md": importing("### alpha\nFirst.\n"),
            "docs/guide.md": "[a](ext/back_glossary.md#alpha)\n",
        },
    )
    (repo / "docs/ext").symlink_to(outside, target_is_directory=True)
    (outside / "back_glossary.md").symlink_to(repo / "docs/real_glossary.md")
    listed: list[Path] = []
    real_listdir = os.listdir

    def spy(d: object = ".") -> list[str]:
        listed.append(Path(str(d)).resolve())
        return real_listdir(d)  # type: ignore[arg-type]

    monkeypatch.setattr(grt.os, "listdir", spy)
    rc, data = scan(tmp_path, repo / "docs", "--repo-root", str(repo))
    monkeypatch.undo()
    assert rc == 0 and T(data, "alpha")["status"] == "resolved"  # the symlinks lead back inside
    assert outside.resolve() not in listed


def test_repo_root_given_through_a_symlink_still_contains_the_repository(tmp_path: Path) -> None:
    repo = import_repo(
        tmp_path / "repo",
        {
            "docs/glossary.md": importing("### alpha\nFirst.\n", governs="../"),
            "docs/sub/guide.md": "[a](glossary.md#alpha)\n",
        },
    )
    (repo / "docs/sub/glossary.md").symlink_to(repo / "docs/glossary.md")
    (tmp_path / "alias").symlink_to(repo, target_is_directory=True)
    rc, data = scan(tmp_path, repo / "docs", "--repo-root", str(tmp_path / "alias"))
    assert rc == 0 and T(data, "alpha")["status"] == "resolved"


def test_first_referenced_path_names_a_glossary_reached_by_two_paths(tmp_path: Path) -> None:
    repo = import_repo(
        tmp_path,
        {
            "docs/glossary.md": importing("### alpha\nFirst.\n", governs="../"),
            "docs/sub/guide.md": "[a](../glossary.md#alpha)\n[b](glossary.md#alpha)\n",
        },
    )
    (repo / "docs/sub/glossary.md").symlink_to(repo / "docs/glossary.md")
    rc, data = scan(tmp_path, repo / "docs")
    assert rc == 0 and list(data["glossaries"]) == [str(repo / "docs/glossary.md")]


def test_non_printable_character_guard_is_for_named_links_only(tmp_path: Path, capsys) -> None:
    # A named link whose directories hold (or decode to) a control, C1, bidi, or separator
    # character is not a reference and is traced escaped. A `glossary.md` link is matched as
    # released: a raw ESC in its path makes a path that names no file.
    doc = (
        "[a](x%1fy/pay_glossary.md#a) [b](x%c2%9by/pay_glossary.md#a) [c](x%e2%80%aey/pay_glossary.md#a)\n"
        "[d](x%e2%80%a8y/pay_glossary.md#a) [e](x\x1by/pay_glossary.md#a)\n"
        "[f](x\x1bc/glossary.md#alpha)\n"
    )
    repo = import_repo(tmp_path, {"docs/guide.md": doc})
    out = tmp_path / "o.json"
    assert grt.main([str(repo / "docs"), "--debug", "--json", str(out)]) == 1
    data = json.loads(out.read_text(encoding="utf-8"))
    (finding,) = data["terms"].values()
    assert finding["slug"] == "alpha" and finding["status"] == "missing-glossary"
    err = capsys.readouterr().err
    assert err.count("not a reference:") == 5
    assert not any(ln.startswith("[debug] not a reference:") and "\x1b" in ln for ln in err.splitlines())
