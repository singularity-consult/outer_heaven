"""Get a second opinion from Google Gemini on code, architecture or a decision.

Stdlib only (urllib), no third-party packages. Sends requirements plus raw
material (a diff, files, context text and/or images) to the Gemini REST API
and prints structured JSON findings to stdout. Token usage, an estimated cost
and the resolved model version go to stderr, so stdout stays clean JSON. See
../SKILL.md for method and rules.

Review modes (--mode): code (the default), architecture, solution, product
and design. Each non-code mode has its own system prompt and response schema.

Data guard: default-deny. Material may only be sent from repos on the owned
allowlist (matched on the MAIN repo folder name, worktrees resolved). Anything
else is refused before any network call unless --customer-approved is passed,
which stands for Benny's explicit yes for this one run.

Image guard: on top of the path guard. A path says nothing about what a
picture shows, so every run with --images is refused unless --images-approved
is passed, which stands for Benny's explicit yes to send exactly these images.
"""

from __future__ import annotations

import argparse
import base64
import copy
import json
import math
import os
import re
import sys
import urllib.error
import urllib.request
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
DEFAULT_MODEL = "gemini-pro-latest"
DEFAULT_TIMEOUT_S = 300
KEY_ENV_VAR = "GEMINI_API_KEY"

# Repos Benny owns, matched on the main repo's folder name. Default-deny:
# everything not listed here is refused unless --customer-approved is passed.
OWNED_REPOS = frozenset({"outer_heaven", "command-deck", "datavilla"})

# CLI spellings of GenerationConfig.thinkingConfig.thinkingLevel. The API wants
# the uppercase enum name. Which levels a model accepts is NOT checked here:
# the default alias moves between models. What the API does with a level a
# model does not support (an HTTP error or a silent fallback) is not verified.
THINKING_LEVELS = ["minimal", "low", "medium", "high", "xhigh"]

SEVERITIES = ["critical", "major", "minor", "nit"]
VERDICTS = ["approve", "approve_with_changes", "request_changes", "reject"]

SYSTEM_PROMPT = """\
You are an independent senior reviewer giving a second opinion. You are \
adversarial by design: your job is to find what is wrong, missing or risky, \
not to reassure. Assume the author is competent but has blind spots.

Review the MATERIAL against the REQUIREMENTS. Look for:
- requirements that are not met, or met only partly;
- correctness bugs, unhandled edge cases, wrong assumptions;
- security and data-handling problems (secrets, injection, data leaks);
- design choices that will hurt later, and simpler alternatives;
- missing or weak validation and tests.

Rules:
- Only report findings you can tie to a concrete location in the material. \
If you are unsure, say so in the finding; do not invent certainty.
- Do not pad. An empty findings list is a valid answer if the material is sound.
- You have not seen the author's own review or conclusions. Do not guess them.
- Answer in English, as JSON matching the response schema."""

RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "verdict": {"type": "STRING", "enum": VERDICTS},
        "summary": {"type": "STRING"},
        "findings": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "severity": {"type": "STRING", "enum": SEVERITIES},
                    "location": {"type": "STRING"},
                    "issue": {"type": "STRING"},
                    "why_it_matters": {"type": "STRING"},
                    "suggested_fix": {"type": "STRING"},
                    "confidence": {"type": "STRING", "enum": ["high", "medium", "low"]},
                },
                "required": ["severity", "location", "issue", "why_it_matters", "suggested_fix"],
                "propertyOrdering": [
                    "severity",
                    "location",
                    "issue",
                    "why_it_matters",
                    "suggested_fix",
                    "confidence",
                ],
            },
        },
    },
    "required": ["verdict", "summary", "findings"],
    "propertyOrdering": ["verdict", "summary", "findings"],
}

# --------------------------------------------------------------------------
# Review modes. `code` is SYSTEM_PROMPT and RESPONSE_SCHEMA above, unchanged.
# Every other mode has a rubric of named dimensions. A dimension id is both
# the `category` of a finding and the `dimension` of a coverage item.
# --------------------------------------------------------------------------

DEFAULT_MODE = "code"
COVERAGE_ASSESSMENTS = ["problems_found", "no_problems_found", "not_assessable"]

MODE_DIMENSIONS: dict[str, list[tuple[str, str]]] = {
    "architecture": [
        ("layering", "are the layers and their boundaries clear, and does each thing sit in the right layer"),
        ("responsibilities", "does each component have one clear job, or are jobs split or shared so that ownership blurs"),
        ("coupling", "what depends on what; hidden or circular dependencies; what breaks when one part changes"),
        ("scalability", "what happens when the number of parts, users, contributors or the amount of data grows"),
        ("redundancy", "what is superfluous or duplicated"),
        ("gaps", "what is missing that the requirements or the structure itself call for"),
        ("operability", "can the people who own it run, change, debug and recover it"),
        ("requirements_fit", "does the structure meet the stated requirements and constraints"),
    ],
    "solution": [
        ("requirements_coverage", "is each stated need met, met only partly, or not addressed"),
        ("user_flow", "can the user get through each task from start to end; dead ends and missing steps"),
        ("data_model", "entities, keys, ownership and lifecycle of the data; what is stored where"),
        ("integration", "interfaces to other systems, their contracts, and failure handling across those boundaries"),
        ("security_privacy", "access control, secrets, personal data, and what leaves the owner's control"),
        ("operation_and_cost", "who runs it, monitoring and recovery, and the cost to build and to run"),
        ("simpler_alternative", "is there a smaller or already existing solution that meets the same need"),
        ("delivery_risk", "what can make it late, unbuildable or unusable; dependencies and unknowns"),
    ],
    "product": [
        ("target_user", "is it clear who the product is for, and is that group concrete enough to design for"),
        ("problem", "is the problem stated, real for that user, and worth solving"),
        ("unsupported_assumptions", "claims the proposal rests on that the material gives no support for"),
        ("scope_boundary", "what is in, what is out, and where the line is unclear or will creep"),
        ("value_and_differentiation", "why this, compared with what the user does today or can already get"),
        ("risks", "what can make it fail: market, legal, technical, dependencies"),
        ("success_measure", "how anyone will know it worked, and whether that can be measured"),
    ],
    "design": [
        ("task_support", "does the design support the task the user must do"),
        ("hierarchy", "is the most important thing the first thing the eye meets; grouping and order"),
        ("readability", "can text, numbers and labels be read and understood at the size shown"),
        ("consistency", "are the same things shown the same way: colours, terms, formats, alignment"),
        ("accessibility", "contrast, colour as the only signal, text size"),
        ("data_presentation", "chart choice, labels, units, scales, and whether the numbers can be misread"),
    ],
    "advice": [
        ("factual_accuracy", "are the claims of fact (dates, prices, names, requirements, rules) correct; "
         "verify each one where you can and say which ones you could not verify"),
        ("unsupported_assumptions", "what the advice takes for granted that the material gives no support for"),
        ("overconfidence", "where is certainty stated beyond what the basis supports"),
        ("conceded_too_easily", "did the author give in to a counterargument without evidence for that "
         "counterargument"),
        ("missed_risks", "what can go wrong if the advice is followed, that the advice does not name"),
        ("missing_alternatives", "which reasonable options the advice does not consider"),
        ("internal_consistency", "do parts of the advice contradict each other or the stated need"),
    ],
}

MODES = [DEFAULT_MODE, *MODE_DIMENSIONS]

# Per mode: what is reviewed, the level to review at, how `location` is defined.
_MODE_FRAMING: dict[str, tuple[str, str, str]] = {
    "architecture": (
        "the architecture of a system",
        "structure, that is components, layers, responsibilities and the dependencies between them, "
        "not line-level procedure",
        "the component, layer, file or section the finding is about",
    ),
    "solution": (
        "a proposed app or solution",
        "the solution end to end against the stated need (functions, data, integration, security, "
        "operation and cost), not implementation detail inside one file",
        "the part of the solution, the section of the proposal, or the file the finding is about",
    ),
    "product": (
        "a product proposal",
        "the proposal as a product (who it is for, which problem it solves, what it assumes, where its "
        "scope ends), not its wording or layout",
        "the section or the statement of the proposal the finding is about",
    ),
    "design": (
        "a visual design (a report page, a website or an app screen)",
        "what a user sees and must do with it, that is the screen as a whole and its regions, not the "
        "code behind it",
        "the image label and the screen region or visual (for example `image 1, top-left chart`), or the "
        "file and section for text material",
    ),
    "advice": (
        "advice, a plan or a decision, including advice an AI assistant gave",
        "the advice as a basis for a decision (its facts, assumptions, certainty, risks and options), "
        "not its wording",
        "the statement or the section of the advice the finding is about",
    ),
}

# Modes whose material is made of files, where a reviewer can slide down to
# single lines. Only these prompts carry the line-level scope sentence.
_LINE_LEVEL_SCOPE_MODES = frozenset({"architecture", "solution"})
_LINE_LEVEL_SCOPE = (
    " Line-level bugs in a single file are out of scope unless they show a structural problem; "
    "then report the structural problem and use the line as its evidence."
)

_MODE_EXTRA_RULES: dict[str, list[str]] = {
    "design": [
        "Judge only what the images and the text show. Do not guess colours, text or data you cannot "
        "see. A dimension you cannot judge because an image is missing, too small or unclear is "
        "not_assessable.",
    ],
    "advice": [
        "You have no web search in this call. For each claim of fact you rely on, say in the basis or the "
        "finding whether you checked it against the material, judged it from your own training knowledge "
        "(say so, and that it may be out of date), or left it unchecked.",
    ],
}

# Mode with one required answer item per focus question (see _focus_answers_schema).
ADVICE_MODE = "advice"

# How a non-code prompt tells the model to handle the focus.
_FOCUS_RULE_IN_SUMMARY = (
    "- If a FOCUS is given, answer it in the summary, or say that the material does not let you answer it.\n"
)
_FOCUS_RULE_PER_QUESTION = (
    "- Each FOCUS question has an id (Q1, Q2 and so on). Give exactly one `focus_answers` item for every "
    "question, with that id.\n"
    "- `answered` is false when the material does not let you answer the question; then `basis` says why. "
    "A partial answer is `answered: false`, and `basis` names what is missing.\n"
    "- `basis` names what in the material the answer rests on, and for each fact whether you checked it "
    "or it is unchecked.\n"
)

# The last rule: what the model has and has not seen. In advice mode the
# material may itself be an assistant's conclusions, so the code-review
# wording ("you have not seen the author's conclusions") would be false.
_RULE_NOT_SEEN = "- You have not seen the author's own review or conclusions. Do not guess them.\n"
_RULE_NOT_SEEN_ADVICE = (
    "- The material may be advice an AI assistant gave. Judge it as advice. You have not seen anyone's "
    "assessment of it. Do not guess one.\n"
)


def _build_mode_prompt(mode: str) -> str:
    """Build the system prompt of a non-code mode from its rubric and framing."""
    subject, level, location = _MODE_FRAMING[mode]
    dimensions = ";\n".join(f"- {name}: {question}" for name, question in MODE_DIMENSIONS[mode])
    extra = "".join(f"- {rule}\n" for rule in _MODE_EXTRA_RULES.get(mode, []))
    line_level_scope = _LINE_LEVEL_SCOPE if mode in _LINE_LEVEL_SCOPE_MODES else ""
    focus_rule = _FOCUS_RULE_PER_QUESTION if mode == ADVICE_MODE else _FOCUS_RULE_IN_SUMMARY
    not_seen = _RULE_NOT_SEEN_ADVICE if mode == ADVICE_MODE else _RULE_NOT_SEEN
    return (
        f"You are an independent senior reviewer giving a second opinion on {subject}. You are "
        "adversarial by design: your job is to find what is wrong, missing or risky, "
        "not to reassure. Assume the author is competent but has blind spots.\n"
        "\n"
        f"Review the MATERIAL against the REQUIREMENTS at the level of the material: {level}."
        f"{line_level_scope}\n"
        "\n"
        "Assess each of these dimensions. The id before the colon is the `category` of a finding "
        "and the `dimension` of a coverage item:\n"
        f"{dimensions}.\n"
        "\n"
        "Findings:\n"
        f"- `location` is {location}.\n"
        "- `evidence` is a verbatim quote from the material, or the named element (file, section, "
        "component, page, or a visual and its position in the image) that shows the issue. Only "
        "report findings whose evidence a reader can look up in the material.\n"
        "- If you are unsure, say so in the finding; do not invent certainty.\n"
        "- Do not pad. An empty findings list is a valid answer if the material is sound.\n"
        "- Images, when attached, are listed in the MATERIAL section as `image N: <file name>`. "
        "Refer to an image by that label.\n"
        f"{extra}"
        "\n"
        "Coverage:\n"
        "- Give exactly one coverage item for every dimension, also for a dimension with no findings.\n"
        "- `assessment` is problems_found, no_problems_found or not_assessable. `basis` names what in "
        "the material the assessment rests on, or why the dimension could not be assessed.\n"
        "- not_assessable is a valid and expected answer when the material does not show enough to "
        "judge a dimension. Do not guess to fill it.\n"
        "- The summary must not call anything sound, good, correct, accurate, well done or the like "
        "unless that same sentence names the dimension id the praise rests on, and the coverage item "
        "for that dimension says no_problems_found with a basis. A sentence of praise without a "
        "dimension id is treated as unbacked.\n"
        f"{focus_rule}"
        "\n"
        "Rules:\n"
        f"{not_seen}"
        "- Answer in English, as JSON matching the response schema."
    )


def focus_ids_for(focus: Sequence[str]) -> list[str]:
    """Ids of the focus questions in the order given: Q1, Q2, ..."""
    return [f"Q{number}" for number in range(1, len(focus) + 1)]


def _focus_answers_schema(focus_ids: Sequence[str]) -> dict[str, Any]:
    """One required answer item per focus id, and exactly that many items.

    minItems and maxItems are fields of the Schema object in Google's API
    reference for generateContent (typed there as int64 in string form).
    They are sent as integers, which the API accepted in a live call on
    2026-12-03; that the API enforces them was not measured.
    """
    count = len(focus_ids)
    return {
        "type": "ARRAY",
        "minItems": count,
        "maxItems": count,
        "items": {
            "type": "OBJECT",
            "properties": {
                "id": {"type": "STRING", "enum": list(focus_ids)},
                "answered": {"type": "BOOLEAN"},
                "answer": {"type": "STRING"},
                "basis": {"type": "STRING"},
            },
            "required": ["id", "answered", "answer", "basis"],
            "propertyOrdering": ["id", "answered", "answer", "basis"],
        },
    }


def _build_mode_schema(mode: str, focus_ids: Sequence[str] = ()) -> dict[str, Any]:
    """Build the response schema of a non-code mode.

    Same finding fields as RESPONSE_SCHEMA plus `category` and `evidence`, and
    a top-level `coverage` list. Coverage and findings are ordered before the
    summary and the verdict, so the model writes the conclusion last.

    In advice mode with focus questions, a required `focus_answers` list comes
    right after `coverage`. Its id enum is exactly `focus_ids`, so the schema
    is built per call.
    """
    dimension_ids = [name for name, _ in MODE_DIMENSIONS[mode]]
    schema = _base_mode_schema(dimension_ids)
    if mode == ADVICE_MODE and focus_ids:
        schema["properties"]["focus_answers"] = _focus_answers_schema(focus_ids)
        order = ["coverage", "focus_answers", "findings", "summary", "verdict"]
        schema["required"] = list(order)
        schema["propertyOrdering"] = list(order)
    return schema


def _base_mode_schema(dimension_ids: list[str]) -> dict[str, Any]:
    return {
        "type": "OBJECT",
        "properties": {
            "coverage": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "dimension": {"type": "STRING", "enum": dimension_ids},
                        "assessment": {"type": "STRING", "enum": COVERAGE_ASSESSMENTS},
                        "basis": {"type": "STRING"},
                    },
                    "required": ["dimension", "assessment", "basis"],
                    "propertyOrdering": ["dimension", "assessment", "basis"],
                },
            },
            "findings": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "severity": {"type": "STRING", "enum": SEVERITIES},
                        "category": {"type": "STRING", "enum": dimension_ids},
                        "location": {"type": "STRING"},
                        "evidence": {"type": "STRING"},
                        "issue": {"type": "STRING"},
                        "why_it_matters": {"type": "STRING"},
                        "suggested_fix": {"type": "STRING"},
                        "confidence": {"type": "STRING", "enum": ["high", "medium", "low"]},
                    },
                    "required": [
                        "severity",
                        "category",
                        "location",
                        "evidence",
                        "issue",
                        "why_it_matters",
                        "suggested_fix",
                    ],
                    "propertyOrdering": [
                        "severity",
                        "category",
                        "location",
                        "evidence",
                        "issue",
                        "why_it_matters",
                        "suggested_fix",
                        "confidence",
                    ],
                },
            },
            "summary": {"type": "STRING"},
            "verdict": {"type": "STRING", "enum": VERDICTS},
        },
        "required": ["coverage", "findings", "summary", "verdict"],
        "propertyOrdering": ["coverage", "findings", "summary", "verdict"],
    }


def response_schema_for(mode: str, focus_ids: Sequence[str] = ()) -> dict[str, Any]:
    """The schema to send: the fixed one, or in advice mode with focus a per-call one."""
    if mode == ADVICE_MODE and focus_ids:
        return _build_mode_schema(mode, focus_ids)
    return RESPONSE_SCHEMAS[mode]


SYSTEM_PROMPTS: dict[str, str] = {
    DEFAULT_MODE: SYSTEM_PROMPT,
    **{mode: _build_mode_prompt(mode) for mode in MODE_DIMENSIONS},
}
RESPONSE_SCHEMAS: dict[str, dict[str, Any]] = {
    DEFAULT_MODE: RESPONSE_SCHEMA,
    **{mode: _build_mode_schema(mode) for mode in MODE_DIMENSIONS},
}

# --------------------------------------------------------------------------
# Prices. USD per 1 million tokens, paid tier, Standard.
# Source: https://aistudio.google.com/docs/pricing
# Provenance: the page was read through a summarising fetch tool on
# 2026-11-25. The gemini-3.1-pro-preview numbers came from verbatim text. The
# other rows were NOT seen verbatim. Every cost this script prints is an
# estimate from this table, not a number from Google's billing.
# The table is keyed on the RESOLVED model version from the API response
# (`modelVersion`), never on the alias given with --model. Exact match only.
# --------------------------------------------------------------------------

PRICES_AS_OF = "2026-11-25"
TOKENS_PER_PRICE_UNIT = 1_000_000

# Fixed rate, no network call. Source: api.frankfurter.dev, rate of 2026-11-24.
USD_DKK_RATE = 6.8178
USD_DKK_RATE_DATE = "2026-11-24"
USD_DKK_ENV_VAR = "SECOND_OPINION_USD_DKK"


@dataclass(frozen=True)
class PriceTier:
    """One price level. `max_prompt_tokens` None means no upper bound."""

    max_prompt_tokens: int | None
    input_usd: float
    output_usd: float
    label: str


@dataclass(frozen=True)
class PriceRow:
    """The tiers of one model that apply from `effective_from` (inclusive)."""

    effective_from: date
    tiers: tuple[PriceTier, ...]


def _flat(input_usd: float, output_usd: float, effective_from: date = date.min) -> PriceRow:
    return PriceRow(effective_from, (PriceTier(None, input_usd, output_usd, "flat"),))


# gemini-3.6-flash and gemini-3.8-flash: one price up to and including
# 2026-12-31, another from 2027-01-01. The row is picked by the call date.
_FLASH_ROWS = (_flat(0.75, 3.75), _flat(1.50, 7.50, date(2027, 1, 1)))

PRICE_TABLE: dict[str, tuple[PriceRow, ...]] = {
    # The tier is chosen by promptTokenCount and applies to both the input and
    # the output of that call. 200,000 prompt tokens is still the low tier.
    "gemini-3.1-pro-preview": (
        PriceRow(
            date.min,
            (
                PriceTier(200_000, 2.00, 12.00, "<=200k"),
                PriceTier(None, 4.00, 18.00, ">200k"),
            ),
        ),
    ),
    "gemini-3-flash-preview": (_flat(0.50, 3.00),),
    "gemini-3.1-flash-lite": (_flat(0.25, 1.50),),
    "gemini-3.5-flash-lite": (_flat(0.30, 2.50),),
    "gemini-3.6-flash": _FLASH_ROWS,
    "gemini-3.8-flash": _FLASH_ROWS,
}

# --------------------------------------------------------------------------
# Images. PNG, JPEG and WEBP only: the three types on both of Google's lists
# (API reference for generateContent and the image guide, read 2026-11-25).
# The image guide gives 20MB for the whole request with inline image data;
# the decimal reading (20,000,000 bytes) is used because it is the stricter.
# --------------------------------------------------------------------------

IMAGE_EXTENSIONS: dict[str, tuple[str, ...]] = {
    "image/png": (".png",),
    "image/jpeg": (".jpg", ".jpeg"),
    "image/webp": (".webp",),
}
MAX_REQUEST_BYTES = 20_000_000


class SecondOpinionError(Exception):
    """A failure to report to the user with a clear message and exit code 1."""


class GuardRefusal(Exception):
    """The data guard refused the run. Raised before any network call."""


@dataclass(frozen=True)
class RepoInfo:
    """Where a path lives: the working tree root and the main repo's name."""

    worktree_root: Path
    main_repo_root: Path

    @property
    def name(self) -> str:
        return self.main_repo_root.name


@dataclass(frozen=True)
class ImagePart:
    """One image to send: its file name, detected MIME type and raw bytes."""

    name: str
    mime_type: str
    data: bytes


# --------------------------------------------------------------------------
# Repo resolution and the data guard (pure, file reads only, no git calls)
# --------------------------------------------------------------------------


def _read_gitdir_pointer(dot_git_file: Path) -> Path:
    """Read the `gitdir: <path>` line of a `.git` file (worktree or submodule)."""
    text = dot_git_file.read_text(encoding="utf-8").strip()
    prefix = "gitdir:"
    if not text.startswith(prefix):
        raise SecondOpinionError(f"unrecognised .git file: {dot_git_file}")
    target = Path(text[len(prefix) :].strip())
    if not target.is_absolute():
        target = dot_git_file.parent / target
    return target.resolve()


def _main_repo_root_from_gitdir(gitdir: Path, worktree_root: Path) -> Path:
    """Map a linked gitdir to the main repo's working tree root.

    A worktree's gitdir is `<main>/.git/worktrees/<name>` and holds a
    `commondir` file pointing at `<main>/.git`. Anything else (for example a
    submodule) is treated as its own repo, named after its working tree.
    """
    commondir_file = gitdir / "commondir"
    if commondir_file.is_file():
        common = Path(commondir_file.read_text(encoding="utf-8").strip())
        if not common.is_absolute():
            common = gitdir / common
        common = common.resolve()
        if common.name == ".git":
            return common.parent
        return common  # bare repo: the repo folder itself
    parts = gitdir.parts
    if len(parts) >= 3 and parts[-2] == "worktrees" and parts[-3] == ".git":
        return Path(*parts[:-3])
    return worktree_root


def find_repo(path: Path) -> RepoInfo | None:
    """Find the git repo containing `path`, resolving worktrees to the main repo.

    Returns None when the path is not inside any git working tree.
    """
    current = path.resolve()
    if current.is_file():
        current = current.parent
    for candidate in (current, *current.parents):
        dot_git = candidate / ".git"
        if dot_git.is_dir():
            return RepoInfo(worktree_root=candidate, main_repo_root=candidate)
        if dot_git.is_file():
            gitdir = _read_gitdir_pointer(dot_git)
            return RepoInfo(
                worktree_root=candidate,
                main_repo_root=_main_repo_root_from_gitdir(gitdir, candidate),
            )
    return None


def is_owned(repo: RepoInfo | None, owned: frozenset[str] = OWNED_REPOS) -> bool:
    """True only for a repo whose main folder name is on the owned allowlist."""
    if repo is None:
        return False
    return repo.name.lower() in {name.lower() for name in owned}


def check_guard(
    source_repo: Path,
    input_files: list[Path],
    customer_approved: bool,
    owned: frozenset[str] = OWNED_REPOS,
) -> list[str]:
    """Apply the default-deny data rule.

    Returns the list of reasons the run would be refused (empty means allowed).
    With `customer_approved` the reasons are still computed but not enforced;
    the caller decides how to report them.
    """
    reasons: list[str] = []
    checked: list[tuple[str, Path]] = [("--source-repo", source_repo)]
    checked += [("input file", p) for p in input_files]
    for label, path in checked:
        repo = find_repo(path)
        if repo is None:
            reasons.append(f"{label} {path} is not inside any git repo (unknown provenance)")
        elif not is_owned(repo, owned):
            reasons.append(
                f"{label} {path} belongs to repo '{repo.name}' ({repo.main_repo_root}), "
                "which is not on the owned allowlist"
            )
    return reasons


def refusal_text(path_reasons: Sequence[str], images: Sequence[Path]) -> str:
    """Word a guard refusal: unapproved paths, unapproved images, or both.

    `path_reasons` are the reasons from `check_guard` that no
    --customer-approved covers. `images` are the images that no
    --images-approved covers.
    """
    sections: list[str] = []
    if path_reasons:
        sections.append(
            "Material is not from an owned repo:\n"
            + "\n".join(f"  - {r}" for r in path_reasons)
            + "\nCustomer or unknown material needs Benny's explicit yes for this run; "
            "only then rerun with --customer-approved."
        )
    if images:
        sections.append(
            "Images need Benny's explicit yes for this run, wherever the file lies:\n"
            + "\n".join(f"  - image {i}: {path}" for i, path in enumerate(images, start=1))
            + "\nThe path guard cannot see what a picture shows: a screenshot of a customer's "
            "report saved in an owned repo passes it. Only after his explicit yes to send exactly "
            "these images, rerun with --images-approved."
        )
    return "\n".join(sections)


# --------------------------------------------------------------------------
# Request building and response parsing (pure)
# --------------------------------------------------------------------------


def clean_focus(focus: str | Sequence[str] | None) -> list[str]:
    """Normalise --focus (None, one string, or the repeated list) to non-empty, stripped texts."""
    if focus is None:
        return []
    items = [focus] if isinstance(focus, str) else list(focus)
    return [item.strip() for item in items if item and item.strip()]


def render_focus(focus: Sequence[str], numbered: bool) -> str:
    """The text under `## FOCUS`.

    One focus outside advice mode renders as the bare text, exactly as before
    --focus was repeatable (the pinned code-mode request depends on it). Two
    or more, or any focus in advice mode, render as `Q1: ...` lines.
    """
    if len(focus) == 1 and not numbered:
        return focus[0]
    return "\n".join(f"{qid}: {text}" for qid, text in zip(focus_ids_for(focus), focus))


def build_user_prompt(
    requirements: str,
    material: list[tuple[str, str]],
    focus: str | Sequence[str] | None,
    image_names: Sequence[str] = (),
    numbered_focus: bool = False,
) -> str:
    """Assemble the user turn: requirements, optional focus, then raw material.

    Images are not text, so the prompt only lists them by label
    (`image 1: <file name>`), in the order their parts follow the text part.
    `numbered_focus` (advice mode) gives every focus an id, also a single one.
    """
    sections = ["## REQUIREMENTS", requirements.strip() or "(none given)"]
    focus_items = clean_focus(focus)
    if focus_items:
        sections += ["## FOCUS", render_focus(focus_items, numbered_focus)]
    sections.append("## MATERIAL")
    for label, content in material:
        sections += [f"### {label}", "```", content.rstrip(), "```"]
    if image_names:
        listing = "\n".join(f"image {i}: {name}" for i, name in enumerate(image_names, start=1))
        sections += ["### images (attached after this text, in this order)", listing]
    return "\n\n".join(sections)


def detect_image_type(data: bytes) -> str | None:
    """Return the MIME type from the magic bytes: PNG, JPEG or WEBP, else None."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def check_image(name: str, data: bytes) -> str:
    """Return the MIME type of an image, or raise if it may not be sent.

    The type comes from the magic bytes. The file extension must agree with
    it, so a file is never sent as something other than what its name says.
    """
    mime_type = detect_image_type(data)
    if mime_type is None:
        raise SecondOpinionError(
            f"image {name}: not a PNG, JPEG or WEBP file by its magic bytes (only those three types are sent)"
        )
    suffix = Path(name).suffix.lower()
    if suffix not in IMAGE_EXTENSIONS[mime_type]:
        raise SecondOpinionError(
            f"image {name}: the content is {mime_type} but the extension is '{suffix}' "
            f"(expected {' or '.join(IMAGE_EXTENSIONS[mime_type])})"
        )
    return mime_type


def check_request_size(body_bytes: int, limit: int | None = None) -> None:
    """Refuse a request body over the inline-image limit, naming the size."""
    limit = MAX_REQUEST_BYTES if limit is None else limit
    if body_bytes > limit:
        raise SecondOpinionError(
            f"request body is {body_bytes:,} bytes ({body_bytes / 1_000_000:.1f} MB), over the "
            f"{limit:,} byte limit for a request with inline images; send fewer or smaller images"
        )


def build_payload(
    user_prompt: str,
    use_schema: bool,
    thinking_level: str | None = None,
    mode: str = DEFAULT_MODE,
    images: Sequence[ImagePart] = (),
    focus_ids: Sequence[str] = (),
    follow_up: tuple[str, str] | None = None,
) -> dict[str, Any]:
    """Build the generateContent request body.

    `thinking_level` is one of THINKING_LEVELS. When it is None no
    `thinkingConfig` key is sent at all, so the model's own default applies.
    `mode` selects the system prompt and the response schema. Each image
    becomes an `inlineData` part after the text part, in the order given.
    `focus_ids` (advice mode) adds the per-call `focus_answers` field.
    `follow_up` is (previous answer JSON, follow-up text): two more turns,
    a `model` turn and a `user` turn, after the original user turn.
    """
    if mode not in SYSTEM_PROMPTS:
        raise SecondOpinionError(f"unknown mode '{mode}' (choose from: {', '.join(MODES)})")
    generation_config: dict[str, Any] = {"responseMimeType": "application/json"}
    if use_schema:
        generation_config["responseSchema"] = response_schema_for(mode, focus_ids)
    if thinking_level is not None:
        if thinking_level not in THINKING_LEVELS:
            raise SecondOpinionError(
                f"unknown thinking level '{thinking_level}' (choose from: {', '.join(THINKING_LEVELS)})"
            )
        generation_config["thinkingConfig"] = {"thinkingLevel": thinking_level.upper()}
    parts: list[dict[str, Any]] = [{"text": user_prompt}]
    for image in images:
        encoded = base64.b64encode(image.data).decode("ascii")
        parts.append({"inlineData": {"mimeType": image.mime_type, "data": encoded}})
    contents: list[dict[str, Any]] = [{"role": "user", "parts": parts}]
    if follow_up is not None:
        previous_answer, follow_up_text = follow_up
        contents.append({"role": "model", "parts": [{"text": previous_answer}]})
        contents.append({"role": "user", "parts": [{"text": follow_up_text}]})
    return {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPTS[mode]}]},
        "contents": contents,
        "generationConfig": generation_config,
    }


def payload_for_display(payload: dict[str, Any]) -> dict[str, Any]:
    """Copy a request body with image data replaced by a size placeholder.

    Used by --dry-run, so a dry run never dumps megabytes of base64.
    """
    shown = copy.deepcopy(payload)
    for content in shown.get("contents", []):
        for part in content.get("parts", []):
            blob = part.get("inlineData")
            if blob is not None:
                encoded = blob["data"]
                raw_bytes = len(encoded) * 3 // 4 - encoded[-2:].count("=")
                blob["data"] = f"<base64 omitted, {raw_bytes} bytes>"
    return shown


def extract_text(response: dict[str, Any]) -> str:
    """Return the answer text from a generateContent response, skipping thoughts."""
    candidates = response.get("candidates") or []
    if not candidates:
        block = (response.get("promptFeedback") or {}).get("blockReason")
        raise SecondOpinionError(f"no candidates in response (blockReason: {block or 'none given'})")
    candidate = candidates[0]
    parts = (candidate.get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    if not text.strip():
        reason = candidate.get("finishReason", "unknown")
        raise SecondOpinionError(f"empty answer from model (finishReason: {reason})")
    return text


def parse_findings(
    response: dict[str, Any], mode: str = DEFAULT_MODE, focus_ids: Sequence[str] = ()
) -> dict[str, Any]:
    """Parse the model's JSON answer and check it has the expected shape.

    Tolerant on purpose: outside code mode a missing or malformed `coverage`
    becomes an empty list instead of an error, and so does `focus_answers` in
    advice mode with focus. The defects then name what is missing.
    """
    text = extract_text(response)
    try:
        answer = json.loads(text)
    except json.JSONDecodeError as exc:
        finish = (response.get("candidates") or [{}])[0].get("finishReason", "unknown")
        raise SecondOpinionError(
            f"model answer is not valid JSON ({exc}; finishReason: {finish})"
        ) from exc
    if not isinstance(answer, dict) or not isinstance(answer.get("findings"), list):
        raise SecondOpinionError("model answer lacks a 'findings' list")
    answer.setdefault("verdict", "unknown")
    answer.setdefault("summary", "")
    if mode != DEFAULT_MODE and not isinstance(answer.get("coverage"), list):
        answer["coverage"] = []
    if focus_ids and mode == ADVICE_MODE and not isinstance(answer.get("focus_answers"), list):
        answer["focus_answers"] = []
    return answer


# --------------------------------------------------------------------------
# Defects: what the script can see is wrong with an answer (pure)
# --------------------------------------------------------------------------

# Words that make a summary sentence evaluative in the positive sense. Matched
# case-insensitively as whole words (a phrase matches as a whole). A hit is not
# counted when one of the two words before it is a negation ("not", "never",
# "no", "hardly", or a word ending in "n't"), so "the date is not correct" is
# no praise. The list is deliberately short and crude: it is a deterministic
# net, not a judge, and the reviewer adds what it misses with --extra-defect.
PRAISE_LEXICON: tuple[str, ...] = (
    "sound", "good", "correct", "accurate", "well done", "well-founded", "well-reasoned", "solid",
    "strong", "robust", "excellent", "sensible", "reasonable", "realistic", "thorough", "comprehensive",
    "valid", "great", "appropriate",
)
_NEGATIONS = frozenset({"not", "never", "no", "hardly"})

DEFECT_KINDS = (
    "coverage_missing",
    "coverage_empty_basis",
    "focus_missing",
    "focus_unanswered",
    "unbacked_praise",
)

_PRAISE_RE = re.compile(
    r"\b(" + "|".join(re.escape(word) for word in sorted(PRAISE_LEXICON, key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def _blank(value: Any) -> bool:
    return not isinstance(value, str) or not value.strip()


def _is_praise(sentence: str) -> bool:
    """True when the sentence holds a lexicon word with no negation in the two words before it."""
    for match in _PRAISE_RE.finditer(sentence):
        before = re.findall(r"[\w']+", sentence[: match.start()].lower())[-2:]
        if not any(word in _NEGATIONS or word.endswith("n't") for word in before):
            return True
    return False


def _names_dimension(sentence: str, dimension: str) -> bool:
    """The id as a whole word, or the id with spaces for underscores."""
    lowered = sentence.lower()
    spellings = {dimension, dimension.replace("_", " ")}
    return any(re.search(rf"\b{re.escape(spelling)}\b", lowered) for spelling in spellings)


def detect_defects(answer: Mapping[str, Any], mode: str, focus_ids: Sequence[str] = ()) -> list[dict[str, str]]:
    """List what is wrong with a non-code answer, deterministically.

    Kinds (DEFECT_KINDS): a dimension with no coverage item, a coverage item
    with an empty basis, a focus id with no answer item, a focus item that
    is not answered (answered false, or an empty answer or basis), and a
    summary sentence with a praise word that names no dimension whose
    coverage item says no_problems_found with a non-empty basis. Code mode
    has no rubric, so it has no defects.
    """
    if mode == DEFAULT_MODE:
        return []
    defects: list[dict[str, str]] = []
    coverage = [item for item in answer.get("coverage") or [] if isinstance(item, Mapping)]
    covered = {item.get("dimension") for item in coverage}
    for dimension, _ in MODE_DIMENSIONS[mode]:
        if dimension not in covered:
            defects.append({"kind": "coverage_missing", "detail": f"no coverage item for dimension '{dimension}'"})
    for item in coverage:
        if _blank(item.get("basis")):
            defects.append({
                "kind": "coverage_empty_basis",
                "detail": f"the coverage item for '{item.get('dimension')}' has an empty basis",
            })
    if mode == ADVICE_MODE and focus_ids:
        focus_items = [item for item in answer.get("focus_answers") or [] if isinstance(item, Mapping)]
        by_id = {item.get("id"): item for item in focus_items}
        for qid in focus_ids:
            item = by_id.get(qid)
            if item is None:
                defects.append({"kind": "focus_missing", "detail": f"no focus_answers item for {qid}"})
                continue
            problems = []
            if item.get("answered") is not True:
                problems.append("answered is not true")
            if _blank(item.get("answer")):
                problems.append("the answer is empty")
            if _blank(item.get("basis")):
                problems.append("the basis is empty")
            if problems:
                basis = item.get("basis") if not _blank(item.get("basis")) else ""
                detail = f"{qid}: " + ", ".join(problems)
                if basis:
                    detail += f" (basis given: {basis.strip()})"
                defects.append({"kind": "focus_unanswered", "detail": detail})
    backed = {
        item.get("dimension")
        for item in coverage
        if item.get("assessment") == "no_problems_found" and not _blank(item.get("basis"))
    }
    summary = answer.get("summary") if isinstance(answer.get("summary"), str) else ""
    for sentence in _SENTENCE_SPLIT_RE.split(summary.strip()):
        if sentence and _is_praise(sentence) and not any(_names_dimension(sentence, d) for d in backed):
            defects.append({"kind": "unbacked_praise", "detail": f"summary sentence: \"{sentence}\""})
    return defects


# --------------------------------------------------------------------------
# Follow-up: send an answer back with its defects named (pure)
# --------------------------------------------------------------------------

MAX_FOLLOW_UPS = 2

# The keys Gemini writes (part 1). Only these go back in the model turn;
# everything the script added (part 2) stays out.
_PART1_KEYS_CODE = ("verdict", "summary", "findings")
_PART1_KEYS_MODE = ("coverage", "focus_answers", "findings", "summary", "verdict")


class FollowUpRefusal(Exception):
    """A follow-up that may not be sent: cap reached, mode mismatch, nothing to fix."""


def part1_of(answer: Mapping[str, Any], mode: str) -> dict[str, Any]:
    """The part-1 keys of an output, in schema order, and nothing else."""
    keys = _PART1_KEYS_CODE if mode == DEFAULT_MODE else _PART1_KEYS_MODE
    return {key: answer[key] for key in keys if key in answer}


def validate_previous_output(previous: Any) -> dict[str, Any]:
    """Check that a --follow-up file has the shape this script writes.

    The file is Gemini's own earlier answer plus the script's part 2, not new
    material, so it is not path-guarded; but it is sent back to Gemini, so its
    shape is checked strictly before any part of it is used.
    """
    if not isinstance(previous, dict):
        raise SecondOpinionError("--follow-up file is not a JSON object")
    if previous.get("mode") not in MODES:
        raise SecondOpinionError("--follow-up file has no valid 'mode' (is it an output of this script?)")
    if not isinstance(previous.get("findings"), list) or not all(isinstance(f, dict) for f in previous["findings"]):
        raise SecondOpinionError("--follow-up file lacks a 'findings' list of objects")
    if not isinstance(previous.get("summary"), str) or not isinstance(previous.get("verdict"), str):
        raise SecondOpinionError("--follow-up file lacks a string 'summary' and 'verdict'")
    for key in ("coverage", "focus_answers", "defects"):
        if key in previous and not (
            isinstance(previous[key], list) and all(isinstance(item, dict) for item in previous[key])
        ):
            raise SecondOpinionError(f"--follow-up file: '{key}' is not a list of objects")
    iteration = previous.get("iteration", 0)
    if not isinstance(iteration, int) or isinstance(iteration, bool) or iteration < 0:
        raise SecondOpinionError("--follow-up file: 'iteration' is not a whole number from 0")
    return previous


def check_follow_up(previous: Mapping[str, Any], mode: str, defects: Sequence[Mapping[str, str]]) -> int:
    """Refuse a follow-up that may not be sent; return the new iteration number."""
    if previous["mode"] != mode:
        raise FollowUpRefusal(
            f"the previous output is mode '{previous['mode']}' but this run is mode '{mode}'; "
            "a follow-up must repeat the original arguments"
        )
    iteration = int(previous.get("iteration", 0)) + 1
    if iteration > MAX_FOLLOW_UPS:
        raise FollowUpRefusal(
            f"the previous output is already follow-up {iteration - 1}; the cap is {MAX_FOLLOW_UPS} follow-ups "
            "(MAX_FOLLOW_UPS). Report the remaining defects as they are"
        )
    if not defects:
        raise FollowUpRefusal(
            "nothing to fix: the script found no defects in the previous answer and no --extra-defect was given"
        )
    return iteration


def build_follow_up_text(defects: Sequence[Mapping[str, str]]) -> str:
    """The user turn of a follow-up: each defect named, and the ask."""
    lines = "\n".join(f"- [{d['kind']}] {d['detail']}" for d in defects)
    return (
        "Your previous answer has these defects:\n"
        f"{lines}\n\n"
        "Give a corrected, complete answer in the same schema, to the same requirements, focus and material. "
        "Fix each defect: give every missing item; give a basis where it is empty; answer each focus question "
        "in full, or set answered to false and name in the basis what is missing; and for each sentence of "
        "praise either name in that sentence the dimension id it rests on, with a coverage item that says "
        "no_problems_found and a basis, or remove the praise. Keep what was right. Do not add praise to "
        "make the answer look complete."
    )


def total_cost(this_cost: Mapping[str, Any], previous: Mapping[str, Any] | None) -> dict[str, Any]:
    """This call's cost plus the previous output's cost_total (or its cost).

    Null when any part is unknown, with a reason; a partial sum would read as
    the whole.
    """
    parts: list[Mapping[str, Any]] = [this_cost]
    calls = 1
    if previous is not None:
        earlier = previous.get("cost_total") or previous.get("cost")
        if not isinstance(earlier, Mapping):
            return {"usd": None, "dkk": None, "calls": None,
                    "reason": "the previous output carries no cost or cost_total"}
        parts.append(earlier)
        calls += int(earlier.get("calls") or 1)
    if any(not isinstance(part.get("usd"), (int, float)) or not isinstance(part.get("dkk"), (int, float))
           for part in parts):
        return {"usd": None, "dkk": None, "calls": calls,
                "reason": "the cost of at least one call is unknown, so the total is unknown"}
    return {
        "usd": round(sum(part["usd"] for part in parts), 6),
        "dkk": round(sum(part["dkk"] for part in parts), 4),
        "calls": calls,
        "estimate": True,
    }


def usage_lines(response: dict[str, Any]) -> list[str]:
    """Format model version and token usage for stderr."""
    usage = response.get("usageMetadata") or {}
    fields = ["promptTokenCount", "thoughtsTokenCount", "candidatesTokenCount", "totalTokenCount"]
    counts = " ".join(f"{f}={usage.get(f, 0)}" for f in fields)
    return [
        f"model version: {response.get('modelVersion', 'unknown')}",
        f"usage: {counts}",
    ]


USAGE_FIELDS = ["promptTokenCount", "thoughtsTokenCount", "candidatesTokenCount", "totalTokenCount"]


def usage_counts(response: dict[str, Any]) -> dict[str, int]:
    """Return the four token counts as integers (0 when the API left one out)."""
    usage = response.get("usageMetadata") or {}
    return {field: int(usage.get(field) or 0) for field in USAGE_FIELDS}


def find_price(
    model_version: str,
    prompt_tokens: int,
    call_date: date,
    table: Mapping[str, tuple[PriceRow, ...]] = PRICE_TABLE,
) -> PriceTier | None:
    """Look up the price tier for a resolved model version on a call date.

    Exact match on the model version; no prefix matching. Returns None when
    the model is not in the table or no row is in effect on `call_date`.
    """
    rows = [row for row in table.get(model_version, ()) if row.effective_from <= call_date]
    if not rows:
        return None
    row = max(rows, key=lambda r: r.effective_from)
    for tier in row.tiers:
        if tier.max_prompt_tokens is None or prompt_tokens <= tier.max_prompt_tokens:
            return tier
    return None


def estimate_cost(
    model_version: str,
    usage: Mapping[str, Any],
    call_date: date,
    usd_dkk_rate: float = USD_DKK_RATE,
    usd_dkk_rate_source: str = f"fixed, {USD_DKK_RATE_DATE}",
    price_override: tuple[float, float] | None = None,
) -> dict[str, Any]:
    """Estimate the cost of one call from its usageMetadata.

    Thought tokens are billed at the output price. All prompt tokens are
    priced at the full input price: the cache discount is not modelled, so
    with cached tokens the figure is an upper bound. `price_override` is
    (input, output) in USD per 1M tokens and wins over the table.

    A response with no promptTokenCount carried no token usage. It gets no
    number at all, also with a price override: 0 would be a wrong figure.
    """
    prompt = int(usage.get("promptTokenCount") or 0)
    output = int(usage.get("thoughtsTokenCount") or 0) + int(usage.get("candidatesTokenCount") or 0)
    cached = int(usage.get("cachedContentTokenCount") or 0)
    cost: dict[str, Any] = {
        "usd": None,
        "dkk": None,
        "estimate": True,
        "model_version": model_version,
        "prices_as_of": PRICES_AS_OF,
        "tier": None,
        "usd_dkk_rate": usd_dkk_rate,
        "usd_dkk_rate_source": usd_dkk_rate_source,
        "cached_tokens_at_full_rate": cached > 0,
        "note": "",
    }
    if usage.get("promptTokenCount") is None:
        cost["reason"] = (
            "price unknown: the response carried no token usage "
            "(no promptTokenCount in usageMetadata), so there is nothing to price."
        )
        cost["note"] = cost["reason"]
        return cost
    if price_override is not None:
        input_usd, output_usd = price_override
        cost["prices_as_of"] = None
        cost["tier"] = "override"
        notes = [
            f"Prices from --price-in/--price-out ({input_usd:g} in, {output_usd:g} out, "
            "USD per 1M tokens, flat), not from the price table."
        ]
    else:
        tier = find_price(model_version, prompt, call_date)
        if tier is None:
            cost["reason"] = (
                f"price unknown for model version '{model_version}': not in the price table "
                f"as of {PRICES_AS_OF} (exact match only). Pass --price-in and --price-out to price it."
            )
            cost["note"] = cost["reason"]
            return cost
        input_usd, output_usd = tier.input_usd, tier.output_usd
        cost["tier"] = tier.label
        notes = [
            f"Estimate from a price table dated {PRICES_AS_OF} ({input_usd:g} in, {output_usd:g} out, "
            "USD per 1M tokens), not a number from Google's billing."
        ]
    notes.append("Thought tokens are priced at the output price.")
    if cached > 0:
        notes.append(
            f"{cached} cached prompt tokens were priced at the full input rate, so the figure is an upper bound."
        )
    usd = (prompt * input_usd + output * output_usd) / TOKENS_PER_PRICE_UNIT
    cost["usd"] = round(usd, 6)
    cost["dkk"] = round(usd * usd_dkk_rate, 4)
    cost["note"] = " ".join(notes)
    return cost


def cost_line(cost: Mapping[str, Any]) -> str:
    """Format the cost estimate as one stderr line."""
    if cost["usd"] is None:
        return f"cost (estimate): {cost['reason']}"
    if cost["tier"] == "override":
        prices = "prices from --price-in/--price-out (override, flat)"
    else:
        prices = f"prices as of {cost['prices_as_of']} (table), tier {cost['tier']}"
    line = (
        f"cost (estimate): {cost['usd']:.4f} USD = {cost['dkk']:.2f} DKK | {prices} | "
        f"1 USD = {cost['usd_dkk_rate']:g} DKK ({cost['usd_dkk_rate_source']})"
    )
    if cost["cached_tokens_at_full_rate"]:
        line += " | cached tokens priced at the full input rate (upper bound)"
    return line


def cost_total_line(total: Mapping[str, Any]) -> str:
    """Format the summed cost of a follow-up chain as one stderr line."""
    if total["usd"] is None:
        return f"cost total (estimate): unknown, {total['reason']}"
    return f"cost total (estimate): {total['usd']:.4f} USD = {total['dkk']:.2f} DKK over {total['calls']} calls"


def parse_positive_number(text: str, allow_zero: bool = False) -> float:
    """Parse a finite number above zero (or from zero); raise ValueError if not."""
    value = float(text)
    if not math.isfinite(value) or value < 0 or (value == 0 and not allow_zero):
        raise ValueError(f"not a usable number: {text!r}")
    return value


def resolve_usd_dkk(flag_value: float | None, env: Mapping[str, str]) -> tuple[float, str]:
    """Pick the USD to DKK rate: the flag, else the env var, else the constant.

    Returns the rate and where it came from. A bad env value raises
    ValueError; it is never replaced by the constant in silence.
    """
    if flag_value is not None:
        return flag_value, "from --usd-dkk"
    env_text = env.get(USD_DKK_ENV_VAR, "").strip()
    if env_text:
        try:
            return parse_positive_number(env_text), f"from env {USD_DKK_ENV_VAR}"
        except ValueError:
            raise ValueError(
                f"environment variable {USD_DKK_ENV_VAR} is not a usable rate: {env_text!r}"
            ) from None
    return USD_DKK_RATE, f"fixed, {USD_DKK_RATE_DATE}"


def google_error_message(body: bytes) -> str:
    """Extract Google's error message from an error response body."""
    try:
        data = json.loads(body.decode("utf-8", errors="replace"))
    except json.JSONDecodeError:
        return body.decode("utf-8", errors="replace")[:500]
    error = data.get("error") if isinstance(data, dict) else None
    if isinstance(error, dict):
        return f"{error.get('status', '')} {error.get('message', '')}".strip()
    return str(data)[:500]


def redact(text: str, secret: str) -> str:
    """Remove the secret from any text before it can be printed."""
    return text.replace(secret, "***") if secret else text


# --------------------------------------------------------------------------
# I/O at the edges: key lookup, file reading, HTTP
# --------------------------------------------------------------------------


def _key_from_windows_user_env() -> str | None:
    """Read the variable from HKCU\\Environment (the user-level environment).

    Needed because a user variable set after a terminal started is not in that
    terminal's process environment.
    """
    if sys.platform != "win32":
        return None
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            value, value_type = winreg.QueryValueEx(key, KEY_ENV_VAR)
    except FileNotFoundError:
        return None
    if value_type == winreg.REG_EXPAND_SZ:
        value = os.path.expandvars(value)
    return str(value).strip() or None


def get_api_key() -> str:
    """Return the API key from the process env, else the Windows user env."""
    key = os.environ.get(KEY_ENV_VAR, "").strip() or _key_from_windows_user_env()
    if not key:
        raise SecondOpinionError(
            f"{KEY_ENV_VAR} is not set in the process environment"
            + (" or in the Windows user environment (HKCU\\Environment)" if sys.platform == "win32" else "")
        )
    return key


def read_material(
    diff_path: str | None,
    files: list[Path],
    context_path: str | None = None,
    context_label: str | None = None,
    has_images: bool = False,
) -> list[tuple[str, str]]:
    """Read context, diff and files into labelled blocks.

    The diff and the context are a file or '-' for stdin. Context is text
    that is material but not a diff; it is labelled `context: <label>`.
    """
    material: list[tuple[str, str]] = []
    if context_path == "-":
        text = sys.stdin.buffer.read().decode("utf-8", errors="replace")
        material.append((f"context: {context_label or 'stdin'}", text))
    elif context_path:
        label = context_label or Path(context_path).name
        material.append((f"context: {label}", Path(context_path).read_text(encoding="utf-8")))
    if diff_path == "-":
        # Read bytes and decode as UTF-8: on Windows a text-mode pipe would use
        # the locale codepage and mangle (or fail on) a UTF-8 git diff.
        material.append(("diff (stdin)", sys.stdin.buffer.read().decode("utf-8", errors="replace")))
    elif diff_path:
        material.append((f"diff: {Path(diff_path).name}", Path(diff_path).read_text(encoding="utf-8")))
    for path in files:
        material.append((f"file: {path.as_posix()}", path.read_text(encoding="utf-8")))
    if not has_images and (not material or not any(content.strip() for _, content in material)):
        raise SecondOpinionError(
            "no material to review (give --diff, --files, --context and/or --images, "
            "and make sure they are not empty)"
        )
    return material


def read_images(paths: Sequence[Path]) -> list[ImagePart]:
    """Read each image and check its type from the magic bytes."""
    images: list[ImagePart] = []
    for path in paths:
        data = path.read_bytes()
        images.append(ImagePart(name=path.name, mime_type=check_image(path.name, data), data=data))
    return images


def _timeout_message(timeout: int) -> str:
    return f"Gemini did not answer within {timeout}s (raise --timeout)"


def call_gemini(model: str, payload: dict[str, Any], api_key: str, timeout: int) -> dict[str, Any]:
    """POST to generateContent. The key goes only in the x-goog-api-key header."""
    url = f"{API_BASE}/{model}:generateContent"
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        message = redact(google_error_message(exc.read()), api_key)
        raise SecondOpinionError(f"HTTP {exc.code} from Gemini: {message}") from None
    except urllib.error.URLError as exc:
        # A timeout while connecting is wrapped: URLError with a TimeoutError
        # as its reason. Report it like the bare TimeoutError below.
        if isinstance(exc.reason, TimeoutError):
            raise SecondOpinionError(_timeout_message(timeout)) from None
        raise SecondOpinionError(f"network error calling Gemini: {redact(str(exc.reason), api_key)}") from None
    except TimeoutError:
        # Reached when the server accepts the request and then does not answer.
        raise SecondOpinionError(_timeout_message(timeout)) from None


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def _rate_argument(text: str) -> float:
    try:
        return parse_positive_number(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a usable rate: {text!r}") from None


def _price_argument(text: str) -> float:
    try:
        return parse_positive_number(text, allow_zero=True)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a usable price: {text!r}") from None


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Get a second opinion from Gemini. See ../SKILL.md.")
    req = parser.add_mutually_exclusive_group(required=True)
    req.add_argument("--requirements", type=Path, help="file with the requirements text")
    req.add_argument("--requirements-text", help="requirements given inline")
    parser.add_argument("--diff", help="diff file to review, or '-' to read it from stdin")
    parser.add_argument("--files", type=Path, nargs="*", default=[], help="code or design files to review")
    parser.add_argument(
        "--mode",
        choices=MODES,
        default=DEFAULT_MODE,
        help=(
            "kind of review, which selects the system prompt and the response schema "
            f"(default: {DEFAULT_MODE}): code for code and diffs, architecture for how one system is "
            "structured, solution for a proposed app or solution against a stated need, product for a "
            "product proposal, design for a visual design (use --images), advice for advice, a plan or a "
            "decision, including advice an AI assistant gave"
        ),
    )
    parser.add_argument(
        "--context",
        help="text that is material but not a diff (an overview, a design note, a proposal): a file, or '-' for stdin",
    )
    parser.add_argument("--context-label", help="label for the context block (default: the file name, or 'stdin')")
    parser.add_argument(
        "--images",
        type=Path,
        nargs="+",
        default=[],
        help="PNG, JPEG or WEBP images to send with the text; every run with images needs --images-approved",
    )
    parser.add_argument(
        "--images-approved",
        action="store_true",
        help=(
            "Benny has explicitly approved sending exactly these images, for this run only. "
            "Does not replace --customer-approved"
        ),
    )
    parser.add_argument(
        "--focus",
        action="append",
        default=[],
        help=(
            "optional neutral question or focus; repeat it for several. In advice mode each one gets an id "
            "(Q1, Q2, ...) and its own required answer item"
        ),
    )
    parser.add_argument(
        "--follow-up",
        type=Path,
        metavar="PREVIOUS_OUTPUT.json",
        help=(
            "send the same request again with the previous output of this script as the model's answer and "
            "the defects in it named; repeat the original arguments. At most "
            f"{MAX_FOLLOW_UPS} follow-ups"
        ),
    )
    parser.add_argument(
        "--extra-defect",
        action="append",
        default=[],
        metavar="TEXT",
        help="a defect the script cannot see, named by the reviewer (repeatable; needs --follow-up)",
    )
    parser.add_argument(
        "--source-repo",
        type=Path,
        default=Path.cwd(),
        help="repo the material comes from (default: current directory); stdin material is attributed to it",
    )
    parser.add_argument(
        "--customer-approved",
        action="store_true",
        help="Benny has explicitly approved sending this non-owned material, for this run only",
    )
    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"model id (default: {DEFAULT_MODEL})")
    parser.add_argument(
        "--thinking-level",
        choices=THINKING_LEVELS,
        default=None,
        help=(
            "cap the model's reasoning depth (sent as generationConfig.thinkingConfig.thinkingLevel); "
            "default: not sent, the model's own default applies. Not validated per model; "
            "what the API does with a level the model does not support is not verified"
        ),
    )
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_S, help="HTTP timeout in seconds")
    parser.add_argument("--no-schema", action="store_true", help="do not send responseSchema (JSON is still requested)")
    parser.add_argument("--dry-run", action="store_true", help="run the guard and print the request body; no network call")
    parser.add_argument(
        "--usd-dkk",
        type=_rate_argument,
        default=None,
        metavar="RATE",
        help=(
            f"DKK per USD for the cost estimate (default: env {USD_DKK_ENV_VAR}, "
            f"else the fixed rate {USD_DKK_RATE} of {USD_DKK_RATE_DATE})"
        ),
    )
    parser.add_argument(
        "--price-in",
        type=_price_argument,
        default=None,
        metavar="USD",
        help="input price in USD per 1M tokens; overrides the price table (flat, needs --price-out)",
    )
    parser.add_argument(
        "--price-out",
        type=_price_argument,
        default=None,
        metavar="USD",
        help="output price in USD per 1M tokens, thought tokens included (flat, needs --price-in)",
    )
    args = parser.parse_args(argv)
    if (args.price_in is None) != (args.price_out is None):
        parser.error("--price-in and --price-out must be given together")
    if args.diff == "-" and args.context == "-":
        parser.error("--diff - and --context - cannot both read stdin; give one of them as a file")
    if args.context_label is not None and args.context is None:
        parser.error("--context-label needs --context")
    if args.extra_defect and args.follow_up is None:
        parser.error("--extra-defect needs --follow-up")
    try:
        args.usd_dkk_rate, args.usd_dkk_rate_source = resolve_usd_dkk(args.usd_dkk, os.environ)
    except ValueError as exc:
        parser.error(str(exc))
    return args


def run(args: argparse.Namespace) -> int:
    input_files = list(args.files)
    if args.requirements:
        input_files.append(args.requirements)
    if args.diff and args.diff != "-":
        input_files.append(Path(args.diff))
    if args.context and args.context != "-":
        input_files.append(Path(args.context))
    image_paths = list(args.images)
    input_files += image_paths

    # Two guards, both default-deny. The path guard asks where the material
    # lies. The image guard asks for a yes on every image run, because a path
    # says nothing about what a picture shows. Neither flag replaces the other.
    reasons = check_guard(args.source_repo, input_files, args.customer_approved)
    unapproved_paths = reasons if not args.customer_approved else []
    unapproved_images = image_paths if not args.images_approved else []
    if unapproved_paths or unapproved_images:
        raise GuardRefusal(refusal_text(unapproved_paths, unapproved_images))
    if reasons:
        print("data guard: overridden by --customer-approved for:", file=sys.stderr)
        for reason in reasons:
            print(f"  - {reason}", file=sys.stderr)

    requirements = (
        args.requirements_text
        if args.requirements_text is not None
        else args.requirements.read_text(encoding="utf-8")
    )
    material = read_material(
        args.diff,
        list(args.files),
        context_path=args.context,
        context_label=args.context_label,
        has_images=bool(image_paths),
    )
    images = read_images(image_paths)
    if images:
        print("data guard: images released by --images-approved (inline data):", file=sys.stderr)
        for number, (path, image) in enumerate(zip(image_paths, images), start=1):
            print(f"  - image {number}: {path} ({len(image.data):,} bytes, {image.mime_type})", file=sys.stderr)
    focus = clean_focus(args.focus)
    focus_ids = focus_ids_for(focus) if args.mode == ADVICE_MODE else []
    user_prompt = build_user_prompt(
        requirements,
        material,
        focus,
        [image.name for image in images],
        numbered_focus=args.mode == ADVICE_MODE,
    )

    # A follow-up file is not path-guarded: it is Gemini's own earlier answer
    # to material that passed the guard, and that material is read and
    # guarded again above. Its shape is checked, and only the part-1 keys
    # Gemini wrote go back. The defects are recomputed, never read from it.
    previous: dict[str, Any] | None = None
    follow_up: tuple[str, str] | None = None
    sent_defects: list[dict[str, str]] = []
    iteration = 0
    if args.follow_up is not None:
        try:
            raw = json.loads(args.follow_up.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise SecondOpinionError(f"--follow-up file is not valid JSON: {exc}") from exc
        previous = validate_previous_output(raw)
        sent_defects = detect_defects(previous, args.mode, focus_ids) + [
            {"kind": "reviewer_named", "detail": text.strip()} for text in args.extra_defect if text.strip()
        ]
        iteration = check_follow_up(previous, args.mode, sent_defects)
        previous_answer = json.dumps(part1_of(previous, args.mode), indent=2, ensure_ascii=False)
        follow_up = (previous_answer, build_follow_up_text(sent_defects))

    payload = build_payload(
        user_prompt,
        use_schema=not args.no_schema,
        thinking_level=args.thinking_level,
        mode=args.mode,
        images=images,
        focus_ids=focus_ids,
        follow_up=follow_up,
    )
    if images:
        check_request_size(len(json.dumps(payload).encode("utf-8")))
    request_line = f"request: model={args.model} mode={args.mode} prompt_chars={len(user_prompt)}"
    if images:
        request_line += f" images={len(images)}"
    if args.thinking_level is not None:
        request_line += f" thinking_level={args.thinking_level}"
    if focus_ids:
        request_line += f" focus={len(focus_ids)}"
    if follow_up is not None:
        request_line += f" follow_up={iteration} defects_sent={len(sent_defects)}"
    print(request_line, file=sys.stderr)

    if args.dry_run:
        print(json.dumps(payload_for_display(payload), indent=2, ensure_ascii=False))
        print("dry run: no network call made", file=sys.stderr)
        return 0

    api_key = get_api_key()
    response = call_gemini(args.model, payload, api_key, args.timeout)
    for line in usage_lines(response):
        print(line, file=sys.stderr)
    model_version = response.get("modelVersion", "unknown")
    price_override = (args.price_in, args.price_out) if args.price_in is not None else None
    cost = estimate_cost(
        model_version,
        response.get("usageMetadata") or {},
        call_date=datetime.now(timezone.utc).date(),
        usd_dkk_rate=args.usd_dkk_rate,
        usd_dkk_rate_source=args.usd_dkk_rate_source,
        price_override=price_override,
    )
    print(cost_line(cost), file=sys.stderr)
    cost_sum = total_cost(cost, previous)
    if previous is not None:
        print(cost_total_line(cost_sum), file=sys.stderr)
    answer = parse_findings(response, args.mode, focus_ids)
    # Set by the script from API metadata and its own checks; never part of
    # the responseSchema.
    answer["mode"] = args.mode
    answer["model_version"] = model_version
    answer["usage"] = usage_counts(response)
    answer["cost"] = cost
    answer["iteration"] = iteration
    answer["cost_total"] = cost_sum
    if previous is not None:
        answer["defects_sent"] = sent_defects
    if args.mode != DEFAULT_MODE:
        answer["defects"] = detect_defects(answer, args.mode, focus_ids)
        print(f"defects: {len(answer['defects'])}", file=sys.stderr)
    print(json.dumps(answer, indent=2, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    # Model answers can hold any Unicode; a Windows console codepage cannot.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = parse_args(argv)
    try:
        return run(args)
    except GuardRefusal as exc:
        print(f"data guard: REFUSED, nothing was sent. {exc}", file=sys.stderr)
        return 2
    except FollowUpRefusal as exc:
        print(f"follow-up: REFUSED, nothing was sent. {exc}", file=sys.stderr)
        return 2
    except SecondOpinionError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except (OSError, UnicodeDecodeError) as exc:
        print(f"error: could not read input: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
