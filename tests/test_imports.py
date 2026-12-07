"""test_imports — tests for glossarian.imports, contract v1.

Coverage (one or more tests per contract behavior / load-bearing annotation):
  - Behavior 1 (declarations): repeated `imports:` lines and comma lists both contribute, in
    document order with their lines; an empty value is one empty declaration; a glossary
    without the key declares nothing.
  - Behavior 2 (syntax, trust boundary): empty, home-relative, URL, absolute, drive-prefixed,
    backslash, NUL, and a basename that is neither `glossary.md` nor `<name>_glossary.md` are
    rejected before any filesystem access; a relative path to either name passes, with or
    without a directory part.
  - Behavior 3 (resolution, load-bearing ceiling): an import outside the repository root is
    `import-outside-repo`; no root is `import-outside-repo`; `repo_root` overrides the `.git`
    search; a missing file is `import-missing`.
  - Behavior 4 (load): a transitive chain loads in declaration order; a diamond loads the
    shared glossary once; a file without `id: glossary` is `import-not-a-glossary`; an
    undecodable file is `import-unreadable`.
  - Behavior 5 (cycles, load-bearing termination): a self-import, a two-glossary cycle, and a
    longer cycle are each recorded as `import-cycle` with the chain, and `closure()` returns.
  - Behavior 6 (entry): `text` replaces the read of the entry; a missing entry raises.
  - Capability boundary: nothing is written; only `glossary.md` and `<name>_glossary.md` files
    are opened.
  - File names: `is_glossary_name`; several glossaries in one directory import one another,
    cycle included; a symlink to a file with another name and a file stored under another
    letter case are not opened.

Run with:  uv run pytest tests/test_imports.py
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from glossarian import imports, model


def glossary(*import_lines: str, term: str = "alpha") -> str:
    lines = "".join(f"{ln}\n" for ln in import_lines)
    return f"""\
---
id: glossary
is_source_of_truth: true
---

# Glossary

## Governance

```glossary
governs: .
{lines}```

## Definitions

### {term}
A definition of {term}.

## Confusable Pairs

None yet.

## Renames and deprecated terms

None yet.

## Reserved Targets

None.
"""


def repo(tmp_path: Path, files: dict[str, str]) -> Path:
    """A repository (a `.git` directory) holding `files` (relative path -> text)."""
    (tmp_path / ".git").mkdir(parents=True, exist_ok=True)
    for rel, text in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return tmp_path


def codes(node: imports.Node) -> list[str | None]:
    return [e.code for e in node.edges]


# --------------------------------------------------------------------------- #
# Behavior 1 — declarations                                                    #
# --------------------------------------------------------------------------- #


def test_no_imports_key_declares_nothing() -> None:
    assert imports.declared_imports(model.parse(glossary())) == []


def test_repeated_lines_and_comma_lists_in_document_order() -> None:
    m = model.parse(glossary("imports: a/glossary.md, b/glossary.md", "imports: c/glossary.md"))
    decls = imports.declared_imports(m)
    assert [d.value for d in decls] == ["a/glossary.md", "b/glossary.md", "c/glossary.md"]
    assert decls[0].line == decls[1].line == decls[2].line - 1


def test_empty_value_is_one_empty_declaration() -> None:
    decls = imports.declared_imports(model.parse(glossary("imports:")))
    assert [d.value for d in decls] == [""]


# --------------------------------------------------------------------------- #
# Behavior 2 — syntax (runs before any filesystem access)                      #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "value",
    [
        "",
        "~/glossary.md",
        "https://example.test/glossary.md",
        "/etc/glossary.md",
        "C:/x/glossary.md",
        "a\\glossary.md",
        "a/\x00/glossary.md",
        "a/terms.md",
        "a/myglossary.md",
        "a/my-glossary.md",
        "a/_glossary.md",
        "a/Payments_Glossary.md",
        "a/payments_glossary.MD",
        "a/payments_glossary.md.bak",
        "payments_glossary.md/",
        "glossary/card data_glossary.md",
        "glossary/a(b)_glossary.md",
        "glossary/.hidden_glossary.md",
        "a/",
        "a",
    ],
)
def test_malformed_values_rejected(value: str) -> None:
    assert imports.check_import_syntax(value) is not None


@pytest.mark.parametrize(
    "value",
    [
        "a/glossary.md",
        "../shared/glossary.md",
        "./a/b/glossary.md",
        "glossary.md",
        "glossary/payments_glossary.md",
        "payments_glossary.md",
        "../shared/a.b-c_glossary.md",
    ],
)
def test_relative_glossary_paths_pass_syntax(value: str) -> None:
    assert imports.check_import_syntax(value) is None


def test_malformed_value_never_reaches_the_filesystem(tmp_path: Path) -> None:
    # Load-bearing: syntax runs before resolution, so only files named glossary.md are opened.
    root = repo(tmp_path, {"docs/glossary.md": glossary("imports: ../secret.md"), "secret.md": "x"})
    g = imports.load(root / "docs/glossary.md")
    assert codes(g.entry) == [imports.INVALID]
    assert g.nodes == [g.entry]


# --------------------------------------------------------------------------- #
# Behavior 3 — resolution and the repository ceiling                           #
# --------------------------------------------------------------------------- #


def test_import_outside_repository_root_rejected(tmp_path: Path) -> None:
    # Load-bearing: no glossary imports from outside its repository.
    outer = tmp_path / "outer"
    root = repo(outer / "repo", {"docs/glossary.md": glossary("imports: ../../shared/glossary.md")})
    (outer / "shared").mkdir()
    (outer / "shared/glossary.md").write_text(glossary(), encoding="utf-8")
    g = imports.load(root / "docs/glossary.md")
    assert codes(g.entry) == [imports.OUTSIDE_REPO]
    assert g.nodes == [g.entry]


def test_no_repository_root_fails_closed(tmp_path: Path) -> None:
    (tmp_path / "docs/a").mkdir(parents=True)
    (tmp_path / "docs/glossary.md").write_text(glossary("imports: a/glossary.md"), encoding="utf-8")
    (tmp_path / "docs/a/glossary.md").write_text(glossary(), encoding="utf-8")
    if imports.scope.find_repo_root(tmp_path) is not None:
        pytest.skip("the temporary directory is inside a repository")
    g = imports.load(tmp_path / "docs/glossary.md")
    assert codes(g.entry) == [imports.OUTSIDE_REPO]
    # An explicit repo_root replaces the `.git` search.
    g = imports.load(tmp_path / "docs/glossary.md", repo_root=tmp_path)
    assert codes(g.entry) == [None]
    assert len(g.nodes) == 2


def test_missing_file_is_import_missing(tmp_path: Path) -> None:
    root = repo(tmp_path, {"docs/glossary.md": glossary("imports: nope/glossary.md")})
    g = imports.load(root / "docs/glossary.md")
    assert codes(g.entry) == [imports.MISSING]
    with pytest.raises(imports.ImportPathError) as exc:
        imports.resolve_import(root / "docs/glossary.md", "nope/glossary.md")
    assert exc.value.code == imports.MISSING


# --------------------------------------------------------------------------- #
# Behavior 4 — load                                                            #
# --------------------------------------------------------------------------- #


def test_transitive_chain_in_declaration_order(tmp_path: Path) -> None:
    # Load-bearing: node order is entry first, then depth-first in declaration order.
    root = repo(
        tmp_path,
        {
            "docs/glossary.md": glossary("imports: a/glossary.md", "imports: b/glossary.md"),
            "docs/a/glossary.md": glossary("imports: deep/glossary.md", term="a"),
            "docs/a/deep/glossary.md": glossary(term="deep"),
            "docs/b/glossary.md": glossary(term="b"),
        },
    )
    entry = Path("docs/glossary.md")
    g = imports.load(root / entry)
    rel = [n.path.relative_to(root).as_posix() for n in g.nodes]
    assert rel == ["docs/glossary.md", "docs/a/glossary.md", "docs/a/deep/glossary.md", "docs/b/glossary.md"]
    assert [n.path.relative_to(root).as_posix() for n in g.closure(g.nodes[1])] == ["docs/a/deep/glossary.md"]
    assert g.closure(g.nodes[3]) == []
    assert g.nodes[2].imported_by == [g.nodes[1].path]


def test_display_path_is_relative_to_the_entry_as_given(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = repo(
        tmp_path,
        {"docs/glossary.md": glossary("imports: ../shared/glossary.md"), "shared/glossary.md": glossary(term="s")},
    )
    monkeypatch.chdir(root)
    g = imports.load(Path("docs/glossary.md"))
    assert [str(n.path) for n in g.nodes] == ["docs/glossary.md", "shared/glossary.md"]


def test_diamond_loads_shared_glossary_once(tmp_path: Path) -> None:
    root = repo(
        tmp_path,
        {
            "docs/glossary.md": glossary("imports: a/glossary.md, b/glossary.md"),
            "docs/a/glossary.md": glossary("imports: ../shared/glossary.md", term="a"),
            "docs/b/glossary.md": glossary("imports: ../shared/glossary.md", term="b"),
            "docs/shared/glossary.md": glossary(term="shared"),
        },
    )
    g = imports.load(root / "docs/glossary.md")
    assert len(g.nodes) == 4
    shared = g.nodes[2]
    assert shared.path.name == "glossary.md" and shared.path.parent.name == "shared"
    assert len(shared.imported_by) == 2
    assert all(e.code is None for n in g.nodes for e in n.edges)
    assert len(g.closure(g.entry)) == 3


def test_repeated_declaration_shares_one_node(tmp_path: Path) -> None:
    root = repo(
        tmp_path,
        {"docs/glossary.md": glossary("imports: a/glossary.md, ./a/glossary.md"), "docs/a/glossary.md": glossary()},
    )
    g = imports.load(root / "docs/glossary.md")
    assert len(g.nodes) == 2
    assert g.entry.edges[0].target is g.entry.edges[1].target


def test_not_a_glossary(tmp_path: Path) -> None:
    root = repo(
        tmp_path,
        {"docs/glossary.md": glossary("imports: a/glossary.md"), "docs/a/glossary.md": "# Just a page\n"},
    )
    g = imports.load(root / "docs/glossary.md")
    assert codes(g.entry) == [imports.NOT_A_GLOSSARY]
    assert g.entry.edges[0].target is None


def test_undecodable_import_is_unreadable(tmp_path: Path) -> None:
    root = repo(tmp_path, {"docs/glossary.md": glossary("imports: a/glossary.md")})
    (root / "docs/a").mkdir()
    (root / "docs/a/glossary.md").write_bytes(b"\xff\xfe\x00bad")
    g = imports.load(root / "docs/glossary.md")
    assert codes(g.entry) == [imports.UNREADABLE]


# --------------------------------------------------------------------------- #
# Behavior 5 — cycles                                                          #
# --------------------------------------------------------------------------- #


def test_self_import_is_a_cycle(tmp_path: Path) -> None:
    root = repo(tmp_path, {"docs/glossary.md": glossary("imports: ./glossary.md")})
    g = imports.load(root / "docs/glossary.md")
    assert codes(g.entry) == [imports.CYCLE]
    assert g.closure(g.entry) == []


def test_two_glossary_cycle_recorded_once_and_terminates(tmp_path: Path) -> None:
    # Load-bearing: load() terminates on every input; closure() never loops.
    root = repo(
        tmp_path,
        {
            "docs/glossary.md": glossary("imports: a/glossary.md"),
            "docs/a/glossary.md": glossary("imports: ../glossary.md", term="a"),
        },
    )
    g = imports.load(root / "docs/glossary.md")
    assert len(g.nodes) == 2
    assert codes(g.entry) == [None]
    closing = g.nodes[1].edges[0]
    assert closing.code == imports.CYCLE
    assert closing.target is g.entry
    entry_path, a_path = root / "docs/glossary.md", root / "docs/a/glossary.md"
    assert closing.error == (
        f"`imports: ../glossary.md` closes an import cycle: {entry_path} → {a_path} → {entry_path}"
    )
    assert g.closure(g.entry) == [g.nodes[1]]
    # A cycle edge is recorded, not followed: a glossary's closure never holds its importer.
    assert g.closure(g.nodes[1]) == []
    assert g.entry.imported_by == [a_path]  # the cycle-closing importer is still an importer


def test_longer_cycle_not_through_the_entry(tmp_path: Path) -> None:
    root = repo(
        tmp_path,
        {
            "docs/glossary.md": glossary("imports: a/glossary.md"),
            "docs/a/glossary.md": glossary("imports: ../b/glossary.md", term="a"),
            "docs/b/glossary.md": glossary("imports: ../c/glossary.md", term="b"),
            "docs/c/glossary.md": glossary("imports: ../a/glossary.md", term="c"),
        },
    )
    g = imports.load(root / "docs/glossary.md")
    assert len(g.nodes) == 4
    all_codes = [e.code for n in g.nodes for e in n.edges]
    assert all_codes.count(imports.CYCLE) == 1
    assert len(g.closure(g.entry)) == 3


# --------------------------------------------------------------------------- #
# Behavior 6 — entry; capability boundary                                      #
# --------------------------------------------------------------------------- #


def test_text_replaces_the_entry_read(tmp_path: Path) -> None:
    root = repo(tmp_path, {"docs/glossary.md": glossary(), "docs/a/glossary.md": glossary(term="a")})
    g = imports.load(root / "docs/glossary.md", text=glossary("imports: a/glossary.md"))
    assert len(g.nodes) == 2


def test_missing_entry_raises(tmp_path: Path) -> None:
    with pytest.raises(OSError):
        imports.load(tmp_path / "nope/glossary.md")


def test_load_writes_nothing(tmp_path: Path) -> None:
    root = repo(
        tmp_path,
        {"docs/glossary.md": glossary("imports: a/glossary.md"), "docs/a/glossary.md": glossary(term="a")},
    )
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    imports.load(root / "docs/glossary.md")
    after = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
    assert before == after


# --------------------------------------------------------------------------- #
# Symlinks, identity, depth (behaviors 3, 4, 5)                                #
# --------------------------------------------------------------------------- #


def test_child_imports_resolve_from_the_real_location_not_the_display_path(tmp_path: Path) -> None:
    # Load-bearing: no glossary imports from outside its repository, symlinks included.
    # outer/ is itself a repository holding outer/x/y/glossary.md. repo/link is a symlink to
    # repo/a/b/c, whose glossary imports ../../../x/glossary.md: from the real directory that is
    # repo/x/glossary.md; read lexically from the display path `link/` it would leave the repo.
    outer = tmp_path / "outer"
    repo(outer, {"x/glossary.md": glossary("imports: y/glossary.md", term="outer-x"), "x/y/glossary.md": glossary()})
    root = repo(
        outer / "p/repo",
        {
            "glossary.md": glossary("imports: link/glossary.md"),
            "a/b/c/glossary.md": glossary("imports: ../../../x/glossary.md", term="c"),
            "x/glossary.md": glossary(term="inner-x"),
        },
    )
    (root / "link").symlink_to(root / "a/b/c", target_is_directory=True)
    g = imports.load(root / "glossary.md")
    assert all(e.code is None for n in g.nodes for e in n.edges)
    assert [n.real for n in g.nodes] == [
        (root / "glossary.md").resolve(),
        (root / "a/b/c/glossary.md").resolve(),
        (root / "x/glossary.md").resolve(),
    ]
    assert all(n.real.is_relative_to(root.resolve()) for n in g.nodes)
    assert all(n.path.resolve() == n.real for n in g.nodes)  # every display path leads to its file


def test_symlinked_directory_out_of_the_repository_is_rejected(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "glossary.md").write_text(glossary(), encoding="utf-8")
    root = repo(tmp_path / "repo", {"docs/glossary.md": glossary("imports: ext/glossary.md")})
    (root / "docs/ext").symlink_to(outside, target_is_directory=True)
    g = imports.load(root / "docs/glossary.md")
    assert codes(g.entry) == [imports.OUTSIDE_REPO]


def test_symlink_named_glossary_md_to_another_file_is_not_opened(tmp_path: Path) -> None:
    # Load-bearing: only files named glossary.md are ever opened.
    root = repo(
        tmp_path,
        {"docs/glossary.md": glossary("imports: sub/glossary.md"), "notes.md": glossary(term="notes")},
    )
    (root / "docs/sub").mkdir()
    (root / "docs/sub/glossary.md").symlink_to(root / "notes.md")
    g = imports.load(root / "docs/glossary.md")
    assert codes(g.entry) == [imports.INVALID]
    assert g.nodes == [g.entry]


def test_same_file_by_another_spelling_is_one_glossary(tmp_path: Path) -> None:
    # A second path to the same file (here a symlinked directory) is the same glossary: loaded
    # once, and importing the entry through it is a cycle, not a second copy.
    root = repo(
        tmp_path,
        {"docs/glossary.md": glossary("imports: a/glossary.md, alias/a/glossary.md, alias/glossary.md")},
    )
    (root / "docs/a").mkdir()
    (root / "docs/a/glossary.md").write_text(glossary(term="a"), encoding="utf-8")
    (root / "docs/alias").symlink_to(root / "docs", target_is_directory=True)
    g = imports.load(root / "docs/glossary.md")
    assert len(g.nodes) == 2
    assert codes(g.entry) == [None, None, imports.CYCLE]
    assert g.entry.edges[0].target is g.entry.edges[1].target


def test_very_deep_import_chain_does_not_exhaust_the_stack(tmp_path: Path) -> None:
    depth = 1200
    files = {"n0/glossary.md": glossary("imports: ../n1/glossary.md", term="t0")}
    for i in range(1, depth):
        files[f"n{i}/glossary.md"] = glossary(f"imports: ../n{i + 1}/glossary.md", term=f"t{i}")
    files[f"n{depth}/glossary.md"] = glossary(term=f"t{depth}")
    root = repo(tmp_path, files)
    g = imports.load(root / "n0/glossary.md")
    assert len(g.nodes) == depth + 1
    assert len(g.closure(g.entry)) == depth


# --------------------------------------------------------------------------- #
# Second review round: identity, probe order, stored name, line endings        #
# --------------------------------------------------------------------------- #


def _case_insensitive(tmp_path: Path) -> bool:
    probe = tmp_path / "CaseProbe"
    probe.mkdir()
    return (tmp_path / "caseprobe").exists()


def test_hard_link_to_the_same_file_is_one_glossary(tmp_path: Path) -> None:
    # Behavior 4: identity is the file (device and inode), not the spelling of its path.
    # resolve() does not collapse a hard link, so only the stat identity makes these one node.
    root = repo(
        tmp_path,
        {
            "docs/glossary.md": glossary("imports: a/glossary.md, b/glossary.md"),
            "docs/a/glossary.md": glossary(term="a"),
        },
    )
    (root / "docs/b").mkdir()
    os.link(root / "docs/a/glossary.md", root / "docs/b/glossary.md")
    g = imports.load(root / "docs/glossary.md")
    assert len(g.nodes) == 2 and codes(g.entry) == [None, None]
    assert g.entry.edges[0].target is g.entry.edges[1].target


def test_path_differing_only_in_case_is_one_glossary(tmp_path: Path) -> None:
    if not _case_insensitive(tmp_path):
        pytest.skip("needs a case-insensitive filesystem")
    root = repo(
        tmp_path,
        {
            "docs/glossary.md": glossary("imports: a/glossary.md, A/glossary.md"),
            "docs/a/glossary.md": glossary(term="a"),
        },
    )
    g = imports.load(root / "docs/glossary.md")
    assert len(g.nodes) == 2 and codes(g.entry) == [None, None]


def test_file_stored_under_another_spelling_is_not_opened(tmp_path: Path) -> None:
    # Load-bearing: only files really named glossary.md are opened, whatever the filesystem matches.
    if not _case_insensitive(tmp_path):
        pytest.skip("needs a case-insensitive filesystem")
    root = repo(tmp_path, {"docs/glossary.md": glossary("imports: u/glossary.md")})
    (root / "docs/u").mkdir()
    (root / "docs/u/GLOSSARY.MD").write_text(glossary(term="shouting"), encoding="utf-8")
    g = imports.load(root / "docs/glossary.md")
    assert codes(g.entry) == [imports.INVALID] and g.nodes == [g.entry]


def test_path_outside_the_repository_is_never_probed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Behavior 3: containment is decided before anything asks whether the file exists.
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "glossary.md").write_text(glossary(), encoding="utf-8")
    root = repo(tmp_path / "repo", {"docs/glossary.md": glossary("imports: ../../outside/glossary.md")})
    probed: list[Path] = []
    real_is_file, real_listdir = Path.is_file, os.listdir

    def is_file(self: Path, **kwargs: object) -> bool:
        probed.append(self)
        return real_is_file(self, **kwargs)

    def listdir(path: object = ".") -> list[str]:
        probed.append(Path(str(path)))
        return real_listdir(path)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "is_file", is_file)
    monkeypatch.setattr(os, "listdir", listdir)
    g = imports.load(root / "docs/glossary.md")
    assert codes(g.entry) == [imports.OUTSIDE_REPO]
    assert not any(p.is_relative_to(outside.resolve()) or p.is_relative_to(outside) for p in probed)


def test_imported_file_is_read_without_newline_translation(tmp_path: Path) -> None:
    # A bare carriage return is not a line break for sed; it must not become one on the way in.
    root = repo(tmp_path, {"docs/glossary.md": glossary("imports: a/glossary.md")})
    (root / "docs/a").mkdir()
    (root / "docs/a/glossary.md").write_bytes(glossary(term="a").replace("A definition", "A defi\rnition").encode())
    g = imports.load(root / "docs/glossary.md")
    assert "A defi\rnition of a." in g.nodes[1].text
    assert "\r" not in (root / "docs/glossary.md").read_text(encoding="utf-8")
    crlf = glossary("imports: a/glossary.md").replace("\n", "\r\n")
    (root / "docs/glossary.md").write_bytes(crlf.encode())
    assert imports.load(root / "docs/glossary.md").entry.text == crlf  # the entry too


# --------------------------------------------------------------------------- #
# File names — `glossary.md` or `<name>_glossary.md`                           #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("glossary.md", True),
        ("payments_glossary.md", True),
        ("a.b-c_glossary.md", True),
        ("x__glossary.md", True),
        ("card_data_glossary.md", True),
        ("9_glossary.md", True),
        ("__glossary.md", False),
        ("_glossary.md", False),
        (".x_glossary.md", False),
        ("-x_glossary.md", False),
        ("card data_glossary.md", False),
        ("a(b)_glossary.md", False),
        ("a#b_glossary.md", False),
        ("payments_glossary.md\n", False),
        ("myglossary.md", False),
        ("my-glossary.md", False),
        ("Glossary.md", False),
        ("payments_Glossary.md", False),
        ("payments_glossary.MD", False),
        ("payments_glossary.md.bak", False),
        ("glossary.markdown", False),
        ("", False),
    ],
)
def test_is_glossary_name(name: str, expected: bool) -> None:
    # Load-bearing: one definition of "a glossary file name" for the loader and for gather.
    assert imports.is_glossary_name(name) is expected


def test_several_glossaries_share_one_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # The entry imports two files kept side by side; one of them imports a third beside it by
    # bare file name. Each is its own node, in declaration order, with a usable display path.
    root = repo(
        tmp_path,
        {
            "docs/glossary.md": glossary(
                "imports: glossary/payments_glossary.md", "imports: glossary/architecture_glossary.md"
            ),
            "docs/glossary/payments_glossary.md": glossary("imports: iso8583_glossary.md", term="pan"),
            "docs/glossary/iso8583_glossary.md": glossary(term="mti"),
            "docs/glossary/architecture_glossary.md": glossary(term="vault"),
        },
    )
    monkeypatch.chdir(root)
    g = imports.load(Path("docs/glossary.md"))
    assert [str(n.path) for n in g.nodes] == [
        "docs/glossary.md",
        "docs/glossary/payments_glossary.md",
        "docs/glossary/iso8583_glossary.md",
        "docs/glossary/architecture_glossary.md",
    ]
    assert codes(g.entry) == [None, None] and codes(g.nodes[1]) == [None]
    assert g.nodes[2].imported_by == [Path("docs/glossary/payments_glossary.md")]
    assert [str(n.path) for n in g.closure(g.nodes[1])] == ["docs/glossary/iso8583_glossary.md"]


def test_cycle_between_two_glossaries_in_one_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Load-bearing: load() terminates; the chain names the files, which share a directory.
    root = repo(
        tmp_path,
        {
            "docs/glossary.md": glossary("imports: glossary/a_glossary.md"),
            "docs/glossary/a_glossary.md": glossary("imports: b_glossary.md", term="a"),
            "docs/glossary/b_glossary.md": glossary("imports: a_glossary.md", term="b"),
        },
    )
    monkeypatch.chdir(root)
    g = imports.load(Path("docs/glossary.md"))
    assert len(g.nodes) == 3
    closing = g.nodes[2].edges[0]
    assert closing.code == imports.CYCLE
    assert closing.error == (
        "`imports: a_glossary.md` closes an import cycle: docs/glossary/a_glossary.md → "
        "docs/glossary/b_glossary.md → docs/glossary/a_glossary.md"
    )
    assert g.closure(g.nodes[2]) == []


def test_named_glossary_importing_itself_is_a_cycle(tmp_path: Path) -> None:
    root = repo(
        tmp_path,
        {
            "docs/glossary.md": glossary("imports: glossary/a_glossary.md"),
            "docs/glossary/a_glossary.md": glossary("imports: a_glossary.md", term="a"),
        },
    )
    g = imports.load(root / "docs/glossary.md")
    assert codes(g.nodes[1]) == [imports.CYCLE]


def test_file_with_no_glossary_name_beside_the_glossaries_is_not_opened(tmp_path: Path) -> None:
    # Load-bearing: only files with a glossary file name are opened, even from a shared directory.
    root = repo(
        tmp_path,
        {
            "docs/glossary.md": glossary("imports: glossary/notes.md", "imports: glossary/_glossary.md"),
            "docs/glossary/notes.md": glossary(term="notes"),
            "docs/glossary/_glossary.md": glossary(term="nameless"),
        },
    )
    g = imports.load(root / "docs/glossary.md")
    assert codes(g.entry) == [imports.INVALID, imports.INVALID]
    assert g.nodes == [g.entry]


def test_symlink_with_a_glossary_name_to_a_file_with_another_name_is_not_opened(tmp_path: Path) -> None:
    root = repo(
        tmp_path,
        {
            "docs/glossary.md": glossary("imports: glossary/payments_glossary.md"),
            "docs/glossary/notes.md": glossary(term="notes"),
        },
    )
    (root / "docs/glossary/payments_glossary.md").symlink_to(root / "docs/glossary/notes.md")
    g = imports.load(root / "docs/glossary.md")
    assert codes(g.entry) == [imports.INVALID]
    assert "not a file called `glossary.md` or `<name>_glossary.md`" in (g.entry.edges[0].error or "")
    assert g.nodes == [g.entry]


def test_symlink_between_two_glossary_names_is_one_glossary(tmp_path: Path) -> None:
    # A symlink that leads to a file with a glossary name is followed, and is the same glossary
    # as the file it leads to.
    root = repo(
        tmp_path,
        {
            "docs/glossary.md": glossary(
                "imports: glossary/cards_glossary.md", "imports: glossary/payments_glossary.md"
            ),
            "docs/glossary/payments_glossary.md": glossary(term="pan"),
        },
    )
    (root / "docs/glossary/cards_glossary.md").symlink_to(root / "docs/glossary/payments_glossary.md")
    g = imports.load(root / "docs/glossary.md")
    assert len(g.nodes) == 2 and codes(g.entry) == [None, None]
    assert g.entry.edges[0].target is g.entry.edges[1].target


def test_named_glossary_stored_under_another_letter_case_is_not_opened(tmp_path: Path) -> None:
    # Load-bearing: the name is compared as stored, whatever the filesystem matches.
    if not _case_insensitive(tmp_path):
        pytest.skip("needs a case-insensitive filesystem")
    root = repo(tmp_path, {"docs/glossary.md": glossary("imports: glossary/payments_glossary.md")})
    (root / "docs/glossary").mkdir()
    (root / "docs/glossary/Payments_glossary.md").write_text(glossary(term="pan"), encoding="utf-8")
    g = imports.load(root / "docs/glossary.md")
    assert codes(g.entry) == [imports.INVALID] and g.nodes == [g.entry]
    assert "stored under another spelling of `payments_glossary.md`" in (g.entry.edges[0].error or "")


def test_spelling_check_compares_the_stored_name_on_any_filesystem(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The same rule as the test above, made to run on a case-sensitive filesystem too: the
    # directory listing holds another spelling of a name the filesystem says is a file.
    root = repo(
        tmp_path,
        {
            "docs/glossary.md": glossary("imports: glossary/payments_glossary.md"),
            "docs/glossary/payments_glossary.md": glossary(term="pan"),
        },
    )
    monkeypatch.setattr(imports.os, "listdir", lambda _d: ["Payments_glossary.md", "other.md"])
    g = imports.load(root / "docs/glossary.md")
    assert codes(g.entry) == [imports.INVALID] and g.nodes == [g.entry]


def test_directory_that_cannot_be_listed_does_not_block_the_import(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Behavior 3: when the stored name cannot be read, the import is followed and the read
    # itself reports any problem.
    root = repo(
        tmp_path,
        {
            "docs/glossary.md": glossary("imports: glossary/payments_glossary.md"),
            "docs/glossary/payments_glossary.md": glossary(term="pan"),
        },
    )

    def refuse(_d: object) -> list[str]:
        raise PermissionError("no listing")

    monkeypatch.setattr(imports.os, "listdir", refuse)
    g = imports.load(root / "docs/glossary.md")
    assert codes(g.entry) == [None] and len(g.nodes) == 2
