# Glossarian compliance specification

Rules for writing a documentation tree whose glossary passes `glossarian-check` and whose
inbound glossary links pass `glossarian-gather`. Written for agents. Every rule below is
enforced by the tools unless marked *convention*.

## 1. Tools

| Command | Does | Default input |
|---|---|---|
| `glossarian-check [GLOSSARY]` | validates the glossary file's own structure, and the structure of every glossary it imports (§7) | `docs/glossary.md` |
| `glossarian-gather [DOCS_ROOT]` | resolves every `glossary.md#slug` and `<name>_glossary.md#slug` link under `DOCS_ROOT` against the glossary its path names, and checks the linking file may link to that glossary | `docs/` |
| `glossarian-search [QUERY ...] [-g GLOSSARY]` | lists or searches the terms of a glossary and of every glossary it imports, with the file and line that define each (§8) | `docs/glossary.md` |
| `glossarian-template PATH` | writes a blank, compliant glossary to a new file | |
| `glossarian-fix GLOSSARY [--dry-run]` | repairs the trivial issues `check` marks as fixable, in that one file | |

Exit codes for `check`, `gather`, `template`, and `fix`: `0` clean, `1` violations, `2` bad
path or usage. For `search`: `0` something was printed, `1` nothing matched, `2` bad path or
usage. The command names are hyphenated (`glossarian-check`, not `glossarian check`). Run
from the repository root, or pass explicit paths:

```bash
glossarian-check docs/glossary.md
glossarian-gather docs/
glossarian-search working agent
```

`check`, `gather`, and `search` locate the repository root by walking up for `.git`; outside a
repository pass `--repo-root DIR` to each. When `check` reports an issue `fix` can repair,
it prints the exact `glossarian-fix` command and what would change.

## 2. Layout

- A glossary is a markdown file named `glossary.md` or `<name>_glossary.md`
  (`payments_glossary.md`). `<name>` starts with a letter or digit and continues with
  letters, digits, `_`, `.`, and `-`: no spaces, no other punctuation. `_glossary.md` is
  written in lower case. `<name>_glossary.md` is the name for a glossary meant to be
  imported (§7), so that several can share one directory.
- *Convention:* a project's entry glossary is named `glossary.md`, at `docs/glossary.md`. A
  repository may hold several glossaries (for example one for the tooling and one for a
  knowledge base). `check`, `search`, `template`, and `fix` work on whatever file they are
  given, whatever its name.
- Every glossary declares the directory it **governs** (§3, `governs:`), relative to its own
  directory: `../` for `docs/glossary.md` governing the whole repository, `.` for a glossary
  governing only its own directory. A scope never extends above the repository root and
  always contains the glossary itself.
- A document may link only to a glossary whose scope contains it. With nested scopes a
  document may link to any glossary that governs it.
- A glossary may **import** other glossaries (§7). The glossary a project's tools are pointed
  at is its **entry glossary**; the terms of the project are the entry glossary's terms plus
  those of every glossary it imports. A document may also link to any glossary that a
  glossary governing it imports. Imports are optional: a glossary that declares none is a
  complete glossary on its own.
- `glossarian-gather` scans every `*.md` under `DOCS_ROOT` recursively, including the
  glossaries. A scanned file whose front matter contains `archived: true` is skipped. Front
  matter is optional on every file except the glossary.
- To start a new glossary, run `glossarian-template docs/glossary.md` (the directory must
  exist); it writes a file that already passes `check`, with `governs` set to the repository
  root.

## 3. Glossary file structure

The file must contain, in this order:

1. **Front matter.** Line 1 is `---`. A later line is `---`. Between them, `key: value`
   lines. Required: `id: glossary`. Recommended: `is_source_of_truth: true` (its absence
   prints a `warning:` line but exit stays `0`; `fix` adds it). Quotes around values are
   stripped.
2. **Exactly one H1**, text exactly `Glossary`: `# Glossary`. No other `#` heading anywhere
   in the file (headings inside fenced code are ignored).
3. **Five `##` sections, verbatim, each exactly once, in this order:**
   ```
   ## Governance
   ## Definitions
   ## Confusable Pairs
   ## Renames and deprecated terms
   ## Reserved Targets
   ```
   Case and spelling are exact (`Pairs` capitalised; `deprecated terms` lower-case;
   `Targets` capitalised). Additional `##` sections are permitted anywhere and are ignored
   by the order check. Prose may appear between the H1 and `## Governance`.
4. **`## Governance` opens with a field block declaring the scope:**
   ````
   ## Governance

   ```glossary
   governs: ../
   ```
   ````
   The block must be the section's first non-blank content; prose follows it. `governs` is
   required. Its value is a relative path (never absolute, `~`, a URL, or a
   backslash path) that resolves to an existing directory at or below the repository root
   and at or above the glossary's own directory. Missing block, missing key, or an unsafe
   value fails the check. The only other allowed key is the optional `imports` (§7); any
   other key fails the check.

The `## Definitions` section runs from its heading to the next `##` heading (or end of
file), so an extra `##` placed inside it ends it early. Everything inside it is parsed as
term entries by the grammar in §4. Content of the other sections is not validated except
the Reserved Targets table (§4.5); they may use `###` or deeper headings freely (they
become anchors, §5); see §9 for conventions.

## 4. Term entry grammar

Inside `## Definitions`, every entry is:

```
### <term>
<optional field block>
<body>
<blank line>
```

### 4.1 Heading

- Level is exactly `###`. **Any heading of any other level inside `## Definitions` is an
  error**, so never use `####` sub-headings inside a definition body.
- The heading text is the canonical term only. It must not contain any of `(`, `)`, `*`,
  `/`, `:`, `→`. Put qualifiers, aliases, and co-defined forms in the field block or body.
- Backticks, hyphens, underscores, and spaces are allowed. Backticks are stripped from the
  slug; prefer plain text.
- Each heading's slug (§5) must be unique in the file. `Foo bar`, `foo-bar`, and `Foo Bar`
  all slug to `foo-bar` and therefore collide. A slug must also be unique across the file
  and every glossary it imports (§7).
- No content may appear between `## Definitions` and the first `###` heading.

### 4.2 Field block (optional)

A fenced block with info string `glossary`, placed as the first non-blank content after the
heading (a `glossary` fence later in the body is ordinary body text):

````
### working agent
```glossary
aliases: worker, write agent
short: The agent that performs an item's work.
confusable: reviewing agent
see: managed-by
reserved-for: lacey
```
````

- Each line is `key: value`. Allowed keys: `aliases`, `short`, `confusable`, `see`,
  `reserved-for`, `reserved-for-target`. Any other key is an error. A line splits on its
  first `:`, so values may contain colons. `aliases`, `short`, and `confusable` are free
  text. *Convention:* separate multiple `aliases` or `confusable` values with commas; name
  terms in `confusable` as plain text, not slugs.
- `see` must be the **slug** (§5) of another `###` term in this file or in a glossary this
  file imports (§7), e.g. `see: working-agent`, not `see: working agent`. Exactly one slug.
  (`fix` rewrites a term-form value to its slug.)
- `reserved-for` lists one or more **reserved targets** (§4.5) by slug, comma-separated:
  `reserved-for: lacey, auditable-script`. Each must be a term, in this file or in a glossary
  this file imports, whose own field block declares `reserved-for-target: true`.
- `reserved-for-target: true` marks the term as a reserved target (§4.5). `false` or absent
  means it is not one. Any other value is an error.
- The closing fence is required.
- The field block does not count as body. An entry with only a field block has an empty
  body and fails.
- Position matters. The block must come before any prose. A block placed after a body line
  is silently treated as ordinary body: the linter does not complain, but every field in it
  is ignored and a bad `see` goes unreported.

  ````
  WRONG                             RIGHT
  ### token                         ### token
  A unit of text.                   ```glossary
  ```glossary                       aliases: word
  aliases: word                     ```
  ```                               A unit of text.
  ````

### 4.3 Body

- Runs from after the field block to the next heading of any level, or to the end of the
  section. Must contain at least one non-blank line; a list item, table row, or code fence
  counts. *Convention:* start with one plain prose sentence.
- May contain multiple paragraphs, blank lines, lists, tables, and fenced code.
- **A paragraph whose first line begins with `**` is an error** when it follows a blank
  line and is not the body's first line. The linter treats it as an unconverted bold-style
  term. So never start a paragraph with `**Note:**`, `**Example:**`, `**Warning**`, etc.
  Use `Note:` or a list item (`- **Note:**`) instead. Bold inside a line is fine; bold on
  the body's very first line is fine.
- The body's last line must be followed by a blank line before the next `###` heading
  (`fix` inserts a missing one).
- Do not use any `#`-style heading inside a body (see §4.1).

### 4.4 Minimal valid entry

```
### retry budget
The number of times a job may be re-queued before it is marked failed.

```

### 4.5 Reserved targets

A *reserved target* is anything a term can be reserved for: a tool, a convention, a policy,
a repository, a sister project. Each one is itself a term under `## Definitions` with
`reserved-for-target: true`, so links to it resolve, and each one has a row under
`## Reserved Targets`:

````
### lacey
```glossary
reserved-for-target: true
```
The sister project that consumes this vocabulary.

### capability grant
```glossary
reserved-for: lacey
```
A token lacey issues; the term is reserved for lacey's use.

## Reserved Targets

| Target | What it is | Local | Remote |
|---|---|---|---|
| [lacey](glossary.md#lacey) | sister project | ~/repos/lacey | github.com/org/lacey |
````

Rules: every `reserved-for` value is the slug of a `reserved-for-target: true` term; every
such term has exactly one row, in the `## Reserved Targets` table of the file that defines
it, whose **first cell** names it, as a link to its slug (`#lacey`;
the fragment is matched, not the link text) or as its plain, backticked, or bold text; no row
names anything else. Columns after the
first are free text; *convention:* `What it is`, `Local` (where it lives on disk), `Remote`
(where it lives upstream), the last two optional. With no targets, write `None.` under the
heading or keep a header-only table.

## 5. Slugs

The anchor for a heading is computed as GitHub does:

1. remove inline HTML tags;
2. remove ASCII punctuation except `-` and `_`, and remove Unicode General/Supplemental
   punctuation (em dash, en dash, smart quotes, ellipsis);
3. replace every space with `-` (runs are not collapsed: two spaces give `--`);
4. lower-case.

Examples: `Working Agent` → `working-agent`; `human_holds` → `human_holds`;
`` `tally` file `` → `tally-file`; `v2.0 API` → `v20-api`; `A - B` → `a---b`.

Write headings with single spaces and no punctuation beyond `-` and `_` so the slug is
predictable. Every heading in the glossary at every level is a valid anchor, including
`# Glossary` (`#glossary`) and the five sections (`#governance`, `#definitions`,
`#confusable-pairs`, `#renames-and-deprecated-terms`, `#reserved-targets`).

## 6. Linking to the glossary from other docs

- Link form: `[text](<path>glossary.md#<slug>)`, or `[text](<path><name>_glossary.md#<slug>)`
  for a glossary of that name, where `<path>` is the relative path from the
  **linking file's directory** to the glossary: empty for a sibling, `../` from a
  subdirectory, `../docs/` from a sibling tree. The path is resolved exactly as GitHub
  resolves it, so a `docs/`-prefixed link written inside `docs/sub/` points at
  `docs/sub/docs/glossary.md` and fails as `missing-glossary`.
- The linking file must lie inside the scope that glossary governs (§3), or inside the scope
  of a glossary that imports it, directly or transitively (§7). A link from anywhere else
  fails as `out-of-scope`, even if the slug exists.
- `<slug>` must equal the slug of a heading in that glossary. Compute it with §5; do not
  guess from the display text. A miss fails as `unresolved-anchor`.
- Link to the file that **defines** the term. A term defined in an imported glossary is
  linked by that glossary's path, not the entry glossary's: `glossary.md#pan` fails as
  `unresolved-anchor` when `pan` is defined in `glossary/payments_glossary.md`, and the
  report adds `defined in <path>` so the link can be repointed. `glossarian-search` prints
  the defining file of every term.
- A `<name>_glossary.md#<slug>` link is checked like a `glossary.md` link when its path
  names a glossary inside the repository: a readable file whose front matter declares
  `id: glossary` and whose Governance field block declares `governs`. A path inside the
  repository that names no file fails as `missing-glossary`; so does a link whose file name
  is written in another letter case than the file is stored in. The link is **not a glossary reference**,
  and is not checked, when it is a URL (`://`), when its path leaves the repository or
  there is no repository root, or when it names an existing file that is not such a
  glossary (a document that merely has the name). It is also not a reference when it does
  not start a path: the link's path must stand at the start of the line or directly after
  whitespace, `(`, `)`, `<`, `>`, `[`, `]`, a quote, a backtick, `:`, `=`, `*`, or `|`.
  Directories in the path may be percent-encoded (`my%20dir/payments_glossary.md`); the
  file name may not. `glossarian-gather --debug` prints a `not a reference:` line for each.
- A link whose path passes through a symlink is followed only when the symlink leads to a
  glossary file inside the repository that holds the symlink; otherwise it fails as
  `not-a-glossary` (a `glossary.md` link) or is not a reference (a `<name>_glossary.md`
  link).
- The fragment ends at the first whitespace, `(`, `)`, `[`, `]`, `<`, `>`, quote, backtick,
  `#`, or NUL character.
- The scan is textual and not fence-aware. `glossary.md#anything` inside a code span,
  a fenced code block, or an HTML comment is still a reference and must resolve. When
  documenting the link syntax itself, write it so the literal `glossary.md#` does not
  appear, e.g. `glossary.md` + `#slug`.
- Links from a glossary to itself are scanned too and must resolve. Inside
  `payments_glossary.md` a link to one of its own terms is `payments_glossary.md#<slug>`.
- A link to a glossary with no `#fragment` is not checked.
- Plain mentions of a term without a link are never checked. *Convention:* link the first
  mention of each glossary term in each document.
- `glossarian-gather` reports each reference's status (`resolved`, `missing-glossary`,
  `not-a-glossary`, `invalid-scope`, `out-of-scope`, `unresolved-anchor`) and lists every
  glossary it found with the scope it governs. `--glossary PATH` narrows the report to one
  glossary; `--failures` lists only failures.

## 7. Composing glossaries: imports

A glossary that has grown large, or whose terms belong to several unrelated areas, can be
split into several glossaries that one **entry glossary** imports. Each imported glossary is
a complete glossary in its own right, so the same file can be imported by several projects.
Imports are optional; everything in §2 to §6 holds for a glossary that declares none.

### 7.1 Declaring an import

Add one `imports:` line per imported glossary to the Governance field block
(*convention:* after `governs`):

````
## Governance

```glossary
governs: ../
imports: glossary/payments_glossary.md
imports: glossary/architecture_glossary.md
```
````

- The value is the path to the imported file, relative to the **importing glossary's own
  directory**, with `/` separators. Never absolute, `~`, a URL, or a backslash path.
- The path's last component is `<name>_glossary.md` or `glossary.md` (§2). *Convention:*
  name each imported glossary `<subject>_glossary.md` and keep them together in one
  directory beside the entry glossary (`docs/glossary.md` importing
  `glossary/payments_glossary.md`), so adding a subject is adding one file. A glossary in a
  directory of its own (`payments/glossary.md`) is accepted too.
- A value with no `/` names a file in the importing glossary's own directory:
  `imports: iso8583_glossary.md` inside `glossary/payments_glossary.md`.
- The file must exist inside the repository root and declare `id: glossary`.
- The key may be repeated. Several paths on one line, separated by commas, are accepted;
  *convention:* one import per line.
- Imports are transitive: if `payments_glossary.md` imports `iso8583_glossary.md`, the entry
  glossary imports both. A glossary reached by two routes is loaded once.
- **No cycles.** A glossary must not import itself or any glossary that imports it, directly
  or transitively. `check` reports the import that closes the cycle with the chain
  `a_glossary.md → b_glossary.md → a_glossary.md`.

### 7.2 What an imported glossary is

- A file that passes `glossarian-check` by itself: front matter, `# Glossary`, the five
  sections, its own `governs`, its own Confusable Pairs, Renames, and Reserved Targets.
- `glossarian-check` on the entry glossary checks every imported glossary too and reports
  each violation under the path of the file it is in. One command validates the whole set.
- `glossarian-fix` repairs only the file it is given. For a fixable issue in an imported
  glossary, run it on that file; `check` prints the command.
- *Convention:* a glossary meant to be shared declares `governs: .`. That value is valid
  wherever the file is placed, and the importing glossary is what lets the rest of the
  project link to it (§7.4). Several glossaries in one directory may all declare it. Start
  one with `glossarian-template docs/glossary/payments_glossary.md --governs .`; the
  directory `docs/glossary/` must already exist.

### 7.3 Terms across imports

- **A term is defined once** across the entry glossary and everything it imports. The same
  slug in two of those files fails the check at the later definition, naming the first.
  Rename one, or record the other name as an `aliases` value on the entry that stays.
- `see` and `reserved-for` (§4.2) resolve in the glossary that holds them and in every
  glossary it imports. They do not resolve in the other direction: an imported glossary
  cannot name a term of the glossary that imports it, because it must stay valid alone.
- Every other rule is per file: a reserved target's row belongs in the Reserved Targets
  table of the file that defines the target.

### 7.4 Linking

- A link names the file that defines the term (§6):
  `[PAN](glossary/payments_glossary.md#pan)` from a sibling of the entry glossary.
- A document may link to an imported glossary when a glossary that governs the document
  imports it. With `docs/glossary.md` declaring `governs: ../` and importing
  `glossary/payments_glossary.md` (`governs: .`), every document in the repository may link
  to both. `glossarian-gather` finds the importing glossary by looking at every file named
  `glossary.md` or `<name>_glossary.md` in the repository outside directories whose name
  starts with `.`; a glossary under such a directory (`.kb/glossary.md`) extends no
  document's links through its imports.
- The entry glossary itself may link to the terms of its imports. *Convention:* an imported
  glossary does not link to the glossary that imports it.

### 7.5 What goes where (convention)

- Keep in the entry `glossary.md` the terms that belong to this project only: its own
  components, processes, and the names it uses in a way of its own.
- Move a group of terms into its own glossary when the terms are valid in other contexts and
  another project could import them unchanged: an industry vocabulary, a product family, an
  architecture shared by several repositories.
- One subject per imported glossary. Name the file after the subject:
  `payments_glossary.md`, `architecture_glossary.md`.
- Moving a term changes its link target. After a move, run `glossarian-gather`; each stale
  link is listed as `unresolved-anchor` with `defined in <path>`.

## 8. Finding terms: `glossarian-search`

With imports, the terms are spread over several files. `glossarian-search` reads the entry
glossary and everything it imports and prints each term under the path of the file that
defines it, with the line of its `###` heading. Use it instead of `grep` or `sed` on a
single file. It is read-only, and it still works when a glossary fails its check (a broken
import is a `warning:` on stderr).

```bash
glossarian-search                      # every term, names only
glossarian-search --short              # every term with a one-line definition
glossarian-search pan                  # terms whose name or alias contains "pan"
glossarian-search --full --exact pan   # the whole entry for the term or alias "pan"
glossarian-search --text chargeback    # also search inside definitions
glossarian-search --glossaries         # the entry glossary and its imports, as a tree
glossarian-search -g kb/glossary.md working agent
```

- `-g PATH` names the entry glossary; the default is `docs/glossary.md`.
- `QUERY` is plain text, not a pattern; several words are one phrase. It is compared
  ignoring case against each term's name, slug, and `aliases`. An equal name, slug, or alias
  is an exact match; a substring is a partial match. `--exact` keeps exact matches only.
  `--text` also matches inside the entry's text. When no name matches, the entries whose
  text mentions the query are shown instead, under a line that says so.
- Detail: `--terms` prints names, `--short` adds a one-line definition (the `short:` field,
  else the first body line), `--full` prints whole entries. The default is `--terms` without
  a query and `--short` with one.

Output of a list, one group per glossary file:

```
docs/glossary.md — entry glossary
  27: cardholder — The person a payment card was issued to.
docs/glossary/payments_glossary.md — imported by docs/glossary.md
  12: PAN (alias: card number) — The card number printed on a payment card.
  31: card network — A company that routes card payments between banks.

3 matches for "card" in 2 glossaries. Whole entry: glossarian-search --full --exact <term>
```

Each term line is `LINE: term`, where `LINE` is the line of the term's heading in the file
named by the group header, counted as `sed` counts lines. `(alias: X)` means the query
matched alias `X` and not the term's own name; `(text)` means it matched only inside the
entry. `--full` prints each entry verbatim under a header that
carries its line range and slug:

```
==> docs/glossary/payments_glossary.md:12-18 #pan (imported by docs/glossary.md) <==
### PAN
...
```

To read or edit an entry, open the path at that line (`sed -n '12,18p'
docs/glossary/payments_glossary.md`). To link to it, use that path relative to the linking file,
then `#` and the slug (§6).

## 9. Section conventions (not linted)

- **Governance:** after the field block, who may edit the glossary, how terms are added,
  renamed, and retired, and the rule that other docs link rather than redefine.
- **Confusable Pairs:** a table `| Term | Confusable with | Distinction |`. Use the slug of
  each term (as a `glossary.md#slug` link, which is checked) or plain text.
- **Renames and deprecated terms:** a table `| Avoid | Use | Why |`. If there is nothing to
  list, write a single line such as `None yet.`; the section must still exist.
- **Reserved Targets:** the table of §4.5, or `None.`

## 10. Complete minimal glossary

````markdown
---
id: glossary
is_source_of_truth: true
---

# Glossary

Canonical vocabulary for the project. Other documents link here; they do not redefine terms.

## Governance

```glossary
governs: ../
```

This glossary governs the whole repository. Terms are added by pull request. A rename keeps
the old term in the [renames table](glossary.md#renames-and-deprecated-terms) for one release.

## Definitions

### working agent
```glossary
aliases: worker
short: The agent that performs an item's work.
see: reviewing-agent
reserved-for: lacey
```
The write-capable agent that executes an item. Compare the
[reviewing agent](glossary.md#reviewing-agent), which only reads.

### reviewing agent
The read-only agent that assesses a [working agent](glossary.md#working-agent)'s output.

Note: a reviewing agent never writes to the repository.

### human_holds
A gate value meaning a human currently holds the completion token.

### lacey
```glossary
reserved-for-target: true
```
The sister project that consumes this vocabulary and reserves some of its terms.

## Confusable Pairs

| Term | Confusable with | Distinction |
|---|---|---|
| [working agent](glossary.md#working-agent) | [reviewing agent](glossary.md#reviewing-agent) | Working writes; reviewing reads. |

## Renames and deprecated terms

| Avoid | Use | Why |
|---|---|---|
| worker | working agent | Ambiguous with OS worker processes. |

## Reserved Targets

| Target | What it is | Local | Remote |
|---|---|---|---|
| [lacey](glossary.md#lacey) | sister project | ~/repos/lacey | github.com/org/lacey |
````

## 11. Pre-flight checklist

Before running the tools, confirm for the entry glossary and for each glossary it imports:

- [ ] file starts with `---` and front matter has `id: glossary`
- [ ] exactly one `#` heading, text `Glossary`
- [ ] the five `##` sections, spelled exactly, in order
- [ ] `## Governance` opens with a ```glossary block whose keys are `governs` and, when the
      glossary imports others, `imports`; the `governs` value is relative, inside the
      repository, and contains the glossary's directory
- [ ] every `imports` value is a relative path to an existing glossary inside the
      repository, in a file named `<name>_glossary.md` or `glossary.md`, and no glossary
      imports itself, directly or through another
- [ ] every heading under `## Definitions` is `###`; none is `####` or deeper
- [ ] no `(`, `)`, `*`, `/`, `:`, `→` in any `###` heading
- [ ] no two `###` headings share a slug, in one file or across the entry glossary and its
      imports
- [ ] every body has prose; no body paragraph (after the first) starts with `**`
- [ ] a blank line precedes every `###` heading
- [ ] every field block uses only `aliases`, `short`, `confusable`, `see`, `reserved-for`,
      `reserved-for-target`; every `see` value is a slug of a term defined in that file or
      in a glossary it imports
- [ ] every `reserved-for` value is the slug of a `reserved-for-target: true` term, and
      every such term has one row under `## Reserved Targets` whose first cell names it
- [ ] every `glossary.md#slug` and `<name>_glossary.md#slug` in every file (including inside
      code) uses the right relative path to the file that defines the term, comes from a
      file that glossary governs or that a glossary importing it governs, and names a real
      heading slug

Then run `glossarian-check` on the entry glossary and `glossarian-gather` on the docs root,
from the repository root, and require exit `0` from each. If `check` prints `fixable:`
lines, run the `glossarian-fix` command it names and re-check.
