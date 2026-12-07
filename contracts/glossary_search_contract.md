Contract version: v1

# glossary_search — Find and display glossary terms: Contract

`glossarian-search [QUERY ...] [-g GLOSSARY] [--terms | --short | --full] [--exact]
[--text] [--glossaries] [--repo-root DIR]` lists and searches the terms of a glossary **and
of every glossary it imports**, and prints, for each term, the file and line that define it.
A composed glossary has no single file to search with `grep` or `sed`; this command is the
one place to ask "what terms exist", "what does X mean", and "which file do I edit". It is
written for agents: one line per term in the `line: text` shape `grep -n` prints, grouped
under the path of the file the lines are in. Read-only.

## Inputs

- **Argv positionals `QUERY ...`** — zero or more words, joined with single spaces into one
  query. No query lists every term. **Trust:** operator-provided; matched as literal text,
  never as a pattern.
- **`-g PATH` / `--glossary PATH`** — the entry glossary; default `docs/glossary.md`.
  **Trust:** operator-provided. A missing/unreadable path, or a file whose front matter
  does not declare `id: glossary`, is exit 2.
- **`--terms` / `--short` / `--full`** — the detail level (at most one): term names; names
  with a one-line definition; whole entries. Default: `--terms` without a query, `--short`
  with one.
- **`--exact`** — keep only terms whose name, slug, or an alias equals the query.
- **`--text`** — also match the query against each entry's whole text.
- **`--glossaries`** — list the entry glossary and the glossaries it imports, as a tree with
  term counts, instead of terms. Takes no query.
- **`--repo-root DIR`** — the repository root no import may leave (default: the nearest
  `.git` above each importing glossary). A missing directory is exit 2.
- **`--`** — ends option parsing; later words are query words even when they start with `-`.
- **`-h` / `--help`** — print the usage text to stdout and exit 0 before anything is read.
- **The glossary files** — the entry and every glossary its imports reach, loaded by
  `glossarian.imports`. **Trust:** repository content; read and parsed, never executed.

(No stdin. No environment inputs.)

## Outputs

- **stdout — term lists (`--terms`, `--short`).** Terms are grouped by the glossary that
  defines them, the entry glossary first, then each import in the import graph's order;
  a glossary with nothing to show is omitted. Each group is a header line and one line per
  term:

  ```
  docs/glossary.md — entry glossary
    27: working agent — The agent that performs an item's work.
    40: reviewing agent — The read-only agent.
  docs/glossary/shared_glossary.md — imported by docs/glossary.md
    12: operator (alias: human agent) — The person who directs the agents.

  3 matches for "agent" in 2 glossaries. Whole entry: glossarian-search --full --exact <term>
  ```

  The header is `PATH — entry glossary` or `PATH — imported by IMPORTER`, `PATH` being the
  glossary's display path (usable from the working directory) and `IMPORTER` the first
  glossary that imports it. A term line is two spaces, the 1-based line of the term's `###`
  heading right-aligned to the widest line number in the group, `: `, the term as written,
  an optional match note, and under `--short` ` — ` and the one-line definition: the
  entry's `short:` field when it has one, else the first non-blank line of its body cut to
  160 characters with `…`. The match note is ` (alias: A)` when the term's best match is through alias `A` and
  not through its name or slug: the alias equals the query where the name does not, or the
  alias contains the query where neither the name nor the slug does (term `PAN number`
  with alias `pan`, query `pan`, prints `PAN number (alias: pan)`). It is ` (text)` when the
  term matched only through its text. Line numbers count lines as `sed` does: a line ends
  at `\n` only (`glossarian.model.split_lines`), so a form feed or U+2028 inside an entry
  shifts nothing. Within a group,
  exact matches come first, then partial matches, then text matches, each in file order.
  `Load-bearing: PATH plus the line number is what an agent passes to sed or an editor; the
  format is described in GLOSSARIAN_SPEC.md and may be parsed by callers.`
- **stdout — whole entries (`--full`).** For each term, a header
  `==> PATH:START-END #SLUG (ROLE) <==`, the entry's source lines `START..END` verbatim
  (the `###` heading through the last non-blank line of the entry), and a blank line.
  `ROLE` is `entry glossary` or `imported by IMPORTER`. Order as for the lists.
- **stdout — the glossary tree (`--glossaries`).** One line per glossary, indented two
  spaces per import depth under its first importer: `PATH — N term(s)`, the entry glossary's
  line reading `PATH — entry glossary, N term(s)`.
- **stdout — closing line.** After a blank line: the count of terms shown and of the
  glossaries they came from; for a list, a pointer to the next level of detail. The pointer
  after a query is a command to paste, `glossarian-search [-g PATH] [--repo-root DIR] --full
  --exact <term>`, repeating the `-g` and `--repo-root` the caller gave, each value quoted
  for a POSIX shell (`shlex.quote`). When a query
  matched nothing by name and the listing shows text matches instead, a notice line precedes
  the groups saying so.
- **stdout — no match.** `no term, alias, or entry text matches "QUERY" (N terms in K
  glossaries)` (or, under `--exact`, `no term, slug, or alias is exactly "QUERY" (…)`),
  followed by a `closest:` line of up to five near names when there are any. With no query
  and no term in any loaded glossary: `no terms defined (N terms in K glossaries)`.
- **stderr.** One `warning:` line per import that could not be followed
  (`warning: IMPORTER:LINE: reason`), then a line giving the `glossarian-check` command to
  run (the entry path, and `--repo-root` when the caller gave one, shell-quoted); the search
  continues over the glossaries that did load. `error:` lines for exit 2.
- **Character encoding.** Output is written in the stream's encoding; a character the
  stream cannot encode (`—`, `→`, `…`, or a character of a term) is written as `?` and
  never raises.
- **A reader that closes the pipe.** When stdout is closed before the output is written
  (`glossarian-search | head -n 5`), the run ends without a traceback, exit `0`.
- **Exit codes:** `0` at least one term (or the glossary tree) was printed · `1` nothing
  matched, or no term is defined · `2` unreadable entry glossary, not a glossary, or bad usage.
- **No file output.** Never writes, creates, or edits any file.

## Behaviors

1. **Load.** Read the entry glossary and load its import graph with `glossarian.imports`
   (the same loader and the same rules as `glossarian-check`). The terms are the `###`
   entries the model parsed under each glossary's `## Definitions`; aliases are the
   comma-separated values of an entry's `aliases` field.
2. **Tolerate, and say so.** An import the graph could not follow (malformed, outside the
   repository, missing, unreadable, not a glossary, a cycle) is reported on stderr and
   skipped; every glossary that did load is searched. The command does not validate
   structure; that is `glossarian-check`. It shows what the parser sees: in a glossary that
   fails its check, an unclosed field block hides the entries after it, and the search
   prints no warning for that.
   `Load-bearing: an agent can still look a term up while a glossary is mid-edit and
   failing its check.`
3. **Match.** The comparison is case-insensitive and treats any run of whitespace as one
   space. A term is an **exact** match when the query equals its name or an alias, or when
   `github_slug(query)` equals its slug (so `Working Agent`, `working agent`, and
   `working-agent` all name the same entry). It is a **partial** match when the query is a
   substring of its name or of an alias, or `github_slug(query)` is a substring of its slug.
   It is a **text** match when the query is a substring of the entry's text (heading, field
   block, and body). Without a query every term is listed.
4. **Select.** With `--exact`, only exact matches. Otherwise exact and partial matches,
   plus text matches when `--text` is given. When that selects nothing and `--exact` was
   not given, the text matches are shown instead, under a notice that no name matched.
   `Load-bearing: one call answers a lookup; an agent does not need a second call to learn
   that a phrase appears only inside a definition.`
5. **Provenance.** Every listed term is shown under, or with, the display path of the
   glossary file that defines it and the line of its heading; `--full` adds the entry's last
   line and its slug.
   `Load-bearing: this is how an agent learns which imported file to open or edit, and what
   to link to (the file's path plus # plus the slug).`
6. **Defaults for detail.** No query lists names only (`--terms`), so the index of a large
   glossary stays small; a query defaults to `--short`.
7. **No match.** Print the no-match line and up to five closest names by
   `difflib.get_close_matches` over term names and aliases (an alias is shown as `ALIAS
   (alias of TERM)`); exit 1.
8. **Usage errors.** An unknown option, a missing option argument, more than one of
   `--terms` / `--short` / `--full`, `--glossaries` combined with a query or with `--exact`
   / `--text` / a detail level, or `--exact` without a query is exit 2 with one `error:`
   line and a pointer to `--help`.
9. **Help.** `-h` or `--help` anywhere before `--` prints the usage text, with examples, to
   stdout and exits 0 without reading any file.
   `Load-bearing: glossarian_install.sh --check runs glossarian-search --help and expects
   exit 0.`

Anything not listed is undeclared drift.

## Declared capability surface

- **Filesystem reads:** the entry glossary and every glossary its imports reach (files named
  `glossary.md` or `<name>_glossary.md` inside the repository root, read by
  `glossarian.imports`), plus the `.git`
  existence probes of `glossarian.scope`. An `is_dir` probe on `--repo-root`.
  `sys.stdout` and `sys.stderr` are reconfigured to replace unencodable characters.
- **Filesystem writes:** No file is written. After a `BrokenPipeError` only, the null device
  (`os.devnull`) is opened for writing and put in place of the closed stdout descriptor
  (`os.dup2`), so the interpreter's exit-time flush has somewhere to go.
- **Network access:** No network access.
- **Subprocess invocation:** No subprocess invocation.
- **Environment variables read:** No environment variables read.
- **Secrets handled:** No secrets handled.
- **Privilege escalation:** No privilege escalation.

## Assumptions for operation

- Python >= 3.14. Standard library only (`difflib`, `os`, `shlex`, `sys`, `pathlib`, `dataclasses`), plus
  `glossarian.imports`, `glossarian.model`, and `glossarian.github_slug`.
- UTF-8 file I/O; run so the default `docs/glossary.md` resolves, or pass `-g`.
- The entry spans `TermBlock.heading_line..end_line` (model contract v4).

## Anti-patterns this script must not do

- Do **not** treat the query as a regular expression or a glob.
- Do **not** re-implement parsing, the slug, or import resolution; consume
  `glossarian.model`, `glossarian.github_slug`, and `glossarian.imports`.
- Do **not** refuse to search because a glossary fails its check.
- Do **not** print a term without the file that defines it.

## Revision rules

- Changing the line formats, the header formats, the match rules, the default detail level,
  or an exit code is load-bearing: bump the version and update `GLOSSARIAN_SPEC.md`.
- Adding a capability to the declared surface requires operator review.
- A version is ratified only after review; one change is one bump.

## Change log

- **v1** — 2026-12-07: initial version. Created with composable glossaries so that agents
  can search and display terms across an entry glossary and its imports.
  Imported glossaries may be named `<name>_glossary.md` (the rule is `glossarian.imports`'s;
  only the usage example changed).
  Review: 2026-12-07, fresh subagents, three rounds, SAFE TO RUN (read-only confirmed).
  Round 1, 3 MEDIUM: line numbers disagreed with `sed` for unusual break characters
  (`model.split_lines`); a symlinked entry showed a path that did not lead to the file read
  (fixed in `imports`); test gaps (tests added). 4 LOW (an unproducible example and the
  alias-note wording, the undeclared `no terms defined` line, the pointer dropping
  `--repo-root`, a traceback on an ASCII stream): all fixed. Round 2, 3 LOW: the tree and
  the listings disagreed on a glossary's importer; pointers were not shell-quoted; a closed
  pipe raised a traceback: all fixed. Round 3: confirmed, including `| head -n 1` over
  6,000 terms.
