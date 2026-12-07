"""glossarian — parse, model, and lint a deterministically-structured markdown glossary.

The shared parser for the "compliant glossary" doc shape. `model.parse` turns glossary
text into a structural model; `glossary_format_check.validate` lints that model against
the canonical structure; `github_slug` is the GitHub-anchor-faithful slug both rely on.

One parser, two consumers: the standalone linter / CI guard here, and (incrementally)
Sedric's runtime glossary query tool, which layers a semantic term/alias index over the
same model so "structurally compliant" and "parseable by Sedric" cannot diverge.
"""

from __future__ import annotations

from glossarian.github_slug import github_slug
from glossarian.glossary_format_check import FileReport, Violation, validate, validate_tree
from glossarian.imports import ImportGraph, ImportPathError
from glossarian.imports import load as load_imports
from glossarian.model import (
    FieldItem,
    GlossaryModel,
    Line,
    ReservedTargetRow,
    SectionFields,
    StrayBlock,
    TermBlock,
    parse,
)
from glossarian.scope import ScopeError, find_repo_root, governs_path, resolve_scope

__all__ = [
    "FieldItem",
    "FileReport",
    "GlossaryModel",
    "ImportGraph",
    "ImportPathError",
    "Line",
    "ReservedTargetRow",
    "ScopeError",
    "SectionFields",
    "StrayBlock",
    "TermBlock",
    "Violation",
    "find_repo_root",
    "github_slug",
    "governs_path",
    "load_imports",
    "parse",
    "resolve_scope",
    "validate",
    "validate_tree",
]
