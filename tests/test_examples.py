"""test_examples — the shipped example doc sets pass the tools they illustrate.

`examples/tally` is a single-glossary doc set (no imports); `examples/composed` is an entry
glossary that imports two shared glossaries kept in one directory (GLOSSARIAN_SPEC.md §7).
Each must pass `glossarian-check` and `glossarian-gather`, and the composed one must expose
every glossary's terms through `glossarian-search`. The examples are read in place, never written.

Run with:  uv run pytest tests/test_examples.py
"""

from __future__ import annotations

from pathlib import Path

import pytest

from glossarian import gather_reference_terms, glossary_format_check, glossary_search

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


@pytest.mark.parametrize("name", ["tally", "composed"])
def test_example_passes_check_and_gather(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(EXAMPLES / name)
    assert glossary_format_check.main(["docs/glossary.md", "--repo-root", ".", "--quiet"]) == 0
    assert gather_reference_terms.main(["docs", "--repo-root", ".", "--quiet"]) == 0


def test_tally_report_has_no_import_text(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    # A glossary without imports is reported exactly as before imports existed.
    monkeypatch.chdir(EXAMPLES / "tally")
    assert glossary_format_check.main(["docs/glossary.md", "--repo-root", "."]) == 0
    assert capsys.readouterr().out == "OK: docs/glossary.md — 13 definition entries\n"


def test_composed_search_spans_all_three_glossaries(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(EXAMPLES / "composed")
    assert glossary_search.main(["--repo-root", ".", "--glossaries"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[:3] == [
        "docs/glossary.md — entry glossary, 3 terms",
        "  docs/glossary/payments_glossary.md — 3 terms",
        "    docs/glossary/iso8583_glossary.md — 2 terms",
    ]
    assert glossary_search.main(["--repo-root", ".", "--full", "--exact", "MTI"]) == 0
    assert capsys.readouterr().out.startswith("==> docs/glossary/iso8583_glossary.md:")
