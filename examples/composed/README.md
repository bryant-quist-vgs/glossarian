# composed: an entry glossary that imports shared glossaries

A small doc set built from `GLOSSARIAN_SPEC.md` §7. The project's own terms are in
`docs/glossary.md`, the entry glossary. Vocabulary that other projects could reuse unchanged
is kept in one directory, `docs/glossary/`, one file per subject:
`docs/glossary/payments_glossary.md`, which the entry glossary imports, and
`docs/glossary/iso8583_glossary.md`, which the payments glossary imports. Both declare
`governs: .`, so each file can be copied into the glossary directory of another repository
as it is. Adding a subject is adding one file there and one `imports:` line.

Run from this directory:

```bash
glossarian-check docs/glossary.md      # validates all three glossaries
glossarian-gather docs/                # every link resolves; guide.md links into all three
glossarian-search --glossaries         # the import tree
glossarian-search --full --exact pan   # the entry, with the file and lines that define it
```
