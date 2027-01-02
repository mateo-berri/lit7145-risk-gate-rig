from __future__ import annotations

import argparse
import json
import posixpath
import re
import subprocess
import sys
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import partial, reduce
from itertools import chain
from pathlib import Path
from types import MappingProxyType
from typing import Final, Literal, TypeAlias

import yaml
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError
from typing_extensions import ReadOnly, TypedDict

Tier: TypeAlias = Literal["low", "medium", "high"]
ReadFile: TypeAlias = Callable[[str, str], str | None]
RewriteCheck: TypeAlias = Callable[[str | None, str | None], str | None]

TEST_DEF_RE: Final = re.compile(r"^\s*(?:async\s+)?def\s+test_|^\s*(?:it|test)\(|^\s*func\s+Test\w*\(")
TEST_NAME_RE: Final = re.compile(
    r"^\s*(?:async\s+)?def\s+(test_\w+)|^\s*(?:it|test)\(\s*([\"'`])(.+?)\2|^\s*func\s+(Test\w*)\("
)
TEST_CLASS_RE: Final = re.compile(r"^\s*class\s+Test\w*\s*[(:]")
SKIP_RE: Final = re.compile(
    r"pytest\.mark\.(?:skip(?!if)|xfail)|unittest\.skip\b"
    r"|\b(?:it|test|describe)\.(?:skip\(\s*[\"'`]|only\()|\bx(?:it|test|describe)\("
    r"|\bskip(?:if|If)\(\s*True\b|^\s*__test__\s*=\s*False\b"
    r"|\bcollect_ignore(?:_glob)?\s*[+=]|\bdef\s+pytest_(?:ignore_collect|collection_modifyitems)\b"
)
RUST_TEST_ATTRIBUTE_RE: Final = re.compile(r"^#\[\s*(?:\w+::)*(?:test|rstest)\b(?!\s*::)")
RUST_GATE_RE: Final = re.compile(r"^#!?\[\s*(?:ignore\b|cfg\s*\((?!\s*test\s*\)\s*\])|cfg_attr\s*\(.*\bignore\b)")
RUST_FN_RE: Final = re.compile(r"^(?:pub(?:\([^)]*\))?\s+)?(?:(?:const|async|unsafe)\s+)*fn\s+(\w+)")
RUST_MOD_RE: Final = re.compile(r"^(?:pub(?:\([^)]*\))?\s+)?mod\s+(\w+)\s*([;{])")
RUST_ASSERT_RE: Final = re.compile(r"\bassert(?:_eq|_ne)?!\(")
RUST_NON_CODE_RE: Final = re.compile(
    r"//[^\n]*"
    r"|/\*(?:[^*/]|\*(?!/)|/(?!\*)|/\*(?:[^*]|\*(?!/))*\*/)*\*/"
    r'|b?r(#*)".*?"\1'
    r'|b?"(?:\\.|[^"\\])*"'
    r"|b?'(?:\\(?:u\{[0-9a-fA-F]{1,6}\}|.)|[^'\\\n])'",
    re.DOTALL,
)
NON_NEWLINE_RE: Final = re.compile(r"[^\n]")
RUST_TEST_MODULE_NAMES: Final = frozenset({"test", "tests"})
RUST_PATH_ATTRIBUTE_RE: Final = re.compile(r'^#\[\s*path\s*=\s*"([^"]+)"\s*\]')
LEADING_BLOCK_COMMENT_RE: Final = re.compile(r"^(?:\s*/\*.*?\*/|\s*\*/)+")
COMMENT_LINE_RE: Final = re.compile(r"^\s*(?:#(?!!?\[)|//|/\*|\*)")
SKIP_CALL_RE: Final = re.compile(
    r"\bpytest\.(?:skip|importorskip)\(|\b(?:it|test|describe)\.fixme\(|@pytest\.mark\.skipif\(|@unittest\.skip(?:If|Unless)\("
    r"|\bpytestmark\s*=.*\bskipif\(|\btest\.skip\((?!\s*[\"'`])"
    r"|\b(?:it|test|describe)\.(?:skipIf|runIf)\(|\bt\.Skip(?:Now|f)?\(|\braise\s+(?:unittest\.)?SkipTest\b"
)
ASSERT_RE: Final = re.compile(
    r"^\s*assert\b(?!\s+(?:True|1)\s*(?:[,#].*)?$)(?!\s+(\w+)\s*==\s*\1\s*(?:[,#].*)?$)"
    r"|\bexpect\((?!\s*true\s*\)\.toBe\(\s*true\s*\))|\bself\.assert\w*\((?!\s*True\s*\))"
    r"|\bassert_(?:eq|ne)!\(|\.assert_\w+\(|\bpytest\.raises\("
)
DATE_SUFFIX_RE: Final = re.compile(r"(?:-\d{4}-\d{2}-\d{2}|-\d{8}|@\d{8}|-\d{4})$")
CONTROL_CHAR_RE: Final = re.compile(r"[\x00-\x1f\x7f]")
GLOB_TOKEN_RE: Final = re.compile(r"(\*\*/|\*\*|\*|\?)")
DIFF_BLOCK_SEPARATOR: Final = "\ndiff --git "
RENAME_FROM_RE: Final = re.compile(r"^rename from (.+)$")
RENAME_TO_RE: Final = re.compile(r"^rename to (.+)$")
QUOTED_PATH_ESCAPE_RE: Final = re.compile(r'\\(?:([abfnrtv"\\])|([0-7]{3}))')
QUOTED_PATH_ESCAPES: Final = MappingProxyType(
    {"a": "\a", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v", '"': '"', "\\": "\\"}
)
MAX_LISTED_PATHS: Final = 5
RUST_CRATES: Final = ("litellm", "rust", "crates")
JSON_OBJECT: Final = TypeAdapter(dict[str, object])


class SizeLimit(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    lines_under: int = Field(gt=0)
    files_up_to: int = Field(gt=0)


class SizeRules(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    low: SizeLimit
    medium: SizeLimit
    ignore: tuple[str, ...] = ()


class ModuleRules(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    medium_from: int = Field(gt=1)
    high_from: int = Field(gt=1)
    high_spans: Mapping[str, tuple[str, ...]] = MappingProxyType({})


class HighCodeRules(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    suffixes: tuple[str, ...] = ()
    globs: tuple[str, ...] = ()


class PathRules(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    high: tuple[str, ...]
    high_code: HighCodeRules = HighCodeRules()
    medium: tuple[str, ...] = ()
    low: tuple[str, ...]


class RunnerRules(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    include: tuple[str, ...]
    exclude: tuple[str, ...] = ()
    ignore_case: bool = False


class TestRules(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    files: tuple[str, ...]
    runners: tuple[RunnerRules, ...] = ()


class AuthorRules(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    low: tuple[str, ...]


class GuardRules(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    additive_rows: tuple[str, ...] = ()
    cross_region_prefixes: tuple[str, ...] = ()


class RiskConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    paths: PathRules
    modules: ModuleRules
    size: SizeRules
    tests: TestRules
    authors: AuthorRules
    guards: GuardRules = GuardRules()


@dataclass(frozen=True, slots=True)
class PathMatcher:
    patterns: tuple[re.Pattern[str], ...]

    @staticmethod
    def from_globs(globs: Sequence[str], ignore_case: bool = False) -> PathMatcher:
        return PathMatcher(tuple(glob_to_regex(glob, ignore_case) for glob in globs))

    def matches(self, path: str) -> bool:
        return any(pattern.fullmatch(path) for pattern in self.patterns)


@dataclass(frozen=True, slots=True)
class RunnerMatcher:
    include: PathMatcher
    exclude: PathMatcher

    @staticmethod
    def from_rules(rules: RunnerRules) -> RunnerMatcher:
        return RunnerMatcher(
            PathMatcher.from_globs(rules.include, rules.ignore_case),
            PathMatcher.from_globs(rules.exclude, rules.ignore_case),
        )

    def collects(self, path: str) -> bool:
        return self.include.matches(path) and not self.exclude.matches(path)


@dataclass(frozen=True, slots=True)
class RustTest:
    name: str
    gated: bool


@dataclass(frozen=True, slots=True)
class RustModule:
    name: str
    path: str | None


@dataclass(frozen=True, slots=True)
class RustSource:
    tests: tuple[RustTest, ...] = ()
    modules: frozenset[RustModule] = frozenset()
    gated_modules: frozenset[str] = frozenset()
    asserts: int = 0


@dataclass(frozen=True, slots=True)
class RustFile:
    before: RustSource
    after: RustSource
    kept_in_place: bool
    orphaned: tuple[RustTest, ...] = ()


@dataclass(frozen=True, slots=True)
class LostModule:
    declaring_path: str
    module: RustModule
    files: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class FileChange:
    path: str
    added_lines: tuple[str, ...]
    deleted_lines: tuple[str, ...]
    previous_path: str | None = None
    guarded_rewrite: str | None = None
    rust: RustFile | None = None

    @property
    def paths(self) -> tuple[str, ...]:
        return (self.path,) if self.previous_path is None else (self.previous_path, self.path)

    @property
    def line_count(self) -> int:
        return len(self.added_lines) + len(self.deleted_lines)


@dataclass(frozen=True, slots=True)
class Rules:
    config: RiskConfig
    high_paths: PathMatcher
    high_code_paths: PathMatcher
    medium_paths: PathMatcher
    low_paths: PathMatcher
    test_files: PathMatcher
    runners: tuple[RunnerMatcher, ...]
    size_ignored: PathMatcher
    additive_rows: PathMatcher
    spans: tuple[tuple[str, PathMatcher], ...]

    @staticmethod
    def from_config(config: RiskConfig) -> Rules:
        return Rules(
            config=config,
            high_paths=PathMatcher.from_globs(config.paths.high),
            high_code_paths=PathMatcher.from_globs(config.paths.high_code.globs),
            medium_paths=PathMatcher.from_globs(config.paths.medium),
            low_paths=PathMatcher.from_globs(config.paths.low),
            test_files=PathMatcher.from_globs(config.tests.files),
            runners=tuple(RunnerMatcher.from_rules(runner) for runner in config.tests.runners),
            size_ignored=PathMatcher.from_globs(config.size.ignore),
            additive_rows=PathMatcher.from_globs(config.guards.additive_rows),
            spans=tuple((name, PathMatcher.from_globs(globs)) for name, globs in config.modules.high_spans.items()),
        )

    def path_tier(self, path: str) -> Tier:
        if self.high_paths.matches(path):
            return "high"
        if self.medium_paths.matches(path):
            return "medium"
        if self.test_files.matches(path) or self.low_paths.matches(path):
            return "low"
        if path.endswith(self.config.paths.high_code.suffixes) and self.high_code_paths.matches(path):
            return "high"
        return "medium"

    def change_tier(self, change: FileChange) -> Tier:
        rewrite_tier: Final[Tier] = "low" if change.guarded_rewrite is None else "medium"
        return highest((rewrite_tier, *(self.path_tier(path) for path in change.paths)))

    def rewrite_check(self, path: str) -> RewriteCheck | None:
        if not self.additive_rows.matches(path):
            return None
        return partial(rewritten_rows, regions=frozenset(self.config.guards.cross_region_prefixes))

    def collects(self, path: str) -> bool:
        return any(runner.collects(path) for runner in self.runners)

    def collects_test(self, path: str) -> bool:
        return self.test_files.matches(path) and self.collects(path)

    def leaves_test_collection(self, change: FileChange) -> bool:
        previous: Final = change.previous_path
        if previous is None or not self.test_files.matches(previous):
            return False
        if not self.test_files.matches(change.path):
            return True
        if not self.collects(previous):
            return False
        return posixpath.dirname(previous) != posixpath.dirname(change.path) or not self.collects(change.path)

    def is_production(self, change: FileChange) -> bool:
        return self.change_tier(change) != "low"


@dataclass(frozen=True, slots=True)
class Factor:
    name: str
    tier: Tier
    reason: str


class FactorJson(TypedDict):
    name: ReadOnly[str]
    tier: ReadOnly[Tier]
    reason: ReadOnly[str]


class VerdictJson(TypedDict):
    tier: ReadOnly[Tier]
    factors: ReadOnly[tuple[FactorJson, ...]]
    summary: ReadOnly[str]


@dataclass(frozen=True, slots=True)
class Verdict:
    tier: Tier
    factors: tuple[Factor, ...]

    def summary_markdown(self) -> str:
        rows: Final = "\n".join(f"| {factor.name} | {factor.tier} | {factor.reason} |" for factor in self.factors)
        return f"risk: {self.tier} (shadow mode, nothing is blocked)\n\n| factor | tier | why |\n| --- | --- | --- |\n{rows}\n"

    def to_json(self) -> str:
        payload: Final[VerdictJson] = {
            "tier": self.tier,
            "factors": tuple(FactorJson(name=f.name, tier=f.tier, reason=f.reason) for f in self.factors),
            "summary": self.summary_markdown(),
        }
        return json.dumps(payload, indent=2)


def glob_to_regex(pattern: str, ignore_case: bool = False) -> re.Pattern[str]:
    flags: Final = re.DOTALL | re.IGNORECASE if ignore_case else re.DOTALL
    return re.compile("".join(_translate_glob_token(token) for token in GLOB_TOKEN_RE.split(pattern)), flags)


def _translate_glob_token(token: str) -> str:
    match token:
        case "**/":
            return "(?:.*/)?"
        case "**":
            return ".*"
        case "*":
            return "[^/]*"
        case "?":
            return "[^/]"
        case _:
            return re.escape(token)


def load_config(path: Path) -> RiskConfig:
    return RiskConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def parse_diff(diff_text: str) -> tuple[FileChange, ...]:
    blocks: Final = ("\n" + diff_text).split(DIFF_BLOCK_SEPARATOR)[1:]
    return tuple(_parse_block(block) for block in blocks)


def _unquote_git_path(quoted: str) -> str:
    def decode(match: re.Match[str]) -> str:
        return QUOTED_PATH_ESCAPES[match[1]] if match[1] else chr(int(match[2], 8))

    return QUOTED_PATH_ESCAPE_RE.sub(decode, quoted[1:-1])


def _unquote(path: str) -> str:
    return _unquote_git_path(path) if path.startswith('"') else path


def _header_path(header: str) -> str:
    one_side: Final = header[: (len(header) - 1) // 2]
    return _unquote(one_side).removeprefix("a/")


def _rename_side(extended_header: Sequence[str], pattern: re.Pattern[str]) -> str | None:
    return next((_unquote(match[1]) for line in extended_header if (match := pattern.match(line))), None)


def _parse_block(block: str) -> FileChange:
    header, _, body = block.partition("\n")
    lines: Final = body.split("\n")
    first_hunk: Final = next((index for index, line in enumerate(lines) if line.startswith("@@")), len(lines))
    extended_header: Final = lines[:first_hunk]
    hunk_lines: Final = lines[first_hunk:]
    renamed_to: Final = _rename_side(extended_header, RENAME_TO_RE)
    return FileChange(
        path=renamed_to if renamed_to is not None else _header_path(header),
        added_lines=tuple(line[1:] for line in hunk_lines if line.startswith("+")),
        deleted_lines=tuple(line[1:] for line in hunk_lines if line.startswith("-")),
        previous_path=_rename_side(extended_header, RENAME_FROM_RE) if renamed_to is not None else None,
    )


def module_key(path: str) -> str:
    parts: Final = tuple(path.split("/"))
    if parts[0] != "litellm":
        return parts[0]
    if parts[:3] == RUST_CRATES and len(parts) > 4:
        return "/".join(parts[:4])
    return "/".join(parts[:3] if len(parts) > 3 else parts[:2])


def highest(tiers: Sequence[Tier]) -> Tier:
    if "high" in tiers:
        return "high"
    if "medium" in tiers:
        return "medium"
    return "low"


def _shown(path: str) -> str:
    return CONTROL_CHAR_RE.sub(lambda match: f"\\x{ord(match[0]):02x}", path)


def _listed(paths: Sequence[str]) -> str:
    shown: Final = ", ".join(f"`{_shown(path)}`" for path in paths[:MAX_LISTED_PATHS])
    rest: Final = len(paths) - MAX_LISTED_PATHS
    return f"{shown} and {rest} more" if rest > 0 else shown


def paths_factor(changes: Sequence[FileChange], rules: Rules) -> Factor:
    tier: Final = highest(tuple(rules.change_tier(change) for change in changes))
    matching: Final = tuple(change for change in changes if rules.change_tier(change) == tier)
    match tier:
        case "high":
            always_human: Final = tuple(
                path for change in matching for path in change.paths if rules.path_tier(path) == "high"
            )
            return Factor("paths", "high", f"always-human: {_listed(always_human)}")
        case "medium":
            rewritten: Final = tuple(
                f"{change.guarded_rewrite} in `{_shown(change.path)}`" for change in matching if change.guarded_rewrite
            )
            outside: Final = len(matching) - len(rewritten)
            outside_note: Final = (
                (f"{outside} file(s) outside the docs, tests, and model map tiers",) if outside else ()
            )
            return Factor("paths", "medium", "; ".join((*rewritten, *outside_note)))
        case "low":
            return Factor("paths", "low", "docs, tests, or model map only")


def _spans_touched(paths: Sequence[str], rules: Rules) -> tuple[str, ...]:
    return tuple(name for name, matcher in rules.spans if any(matcher.matches(path) for path in paths))


def modules_factor(changes: Sequence[FileChange], rules: Rules) -> Factor:
    production_paths: Final = tuple(
        path for change in changes for path in change.paths if rules.path_tier(path) != "low"
    )
    modules: Final = tuple(sorted(frozenset(module_key(path) for path in production_paths)))
    spans: Final = _spans_touched(production_paths, rules)
    spans_all: Final = bool(rules.spans) and len(spans) == len(rules.spans)
    count: Final = len(modules)
    tier: Final[Tier] = (
        "high"
        if count >= rules.config.modules.high_from or spans_all
        else "medium"
        if count >= rules.config.modules.medium_from
        else "low"
    )
    if not modules:
        return Factor("modules", tier, "no production module")
    spanning: Final = f" spanning {', '.join(spans)}" if spans_all else ""
    return Factor("modules", tier, f"{count} module(s){spanning}: {_listed(modules)}")


def size_factor(changes: Sequence[FileChange], rules: Rules) -> Factor:
    counted: Final = tuple(
        change for change in changes if rules.is_production(change) and not rules.size_ignored.matches(change.path)
    )
    lines: Final = sum(change.line_count for change in counted)
    files: Final = len(counted)
    limits: Final = rules.config.size
    tier: Final[Tier] = (
        "low"
        if lines < limits.low.lines_under and files <= limits.low.files_up_to
        else "medium"
        if lines < limits.medium.lines_under and files <= limits.medium.files_up_to
        else "high"
    )
    return Factor("size", tier, f"{lines} line(s) across {files} file(s) outside the docs, tests, and model map tiers")


def _code(line: str) -> str | None:
    code: Final = LEADING_BLOCK_COMMENT_RE.sub("", line)
    return None if COMMENT_LINE_RE.match(code) else code


def _matching(lines: Sequence[str], pattern: re.Pattern[str]) -> int:
    codes: Final = (_code(line) for line in lines)
    return sum(1 for code in codes if code is not None and pattern.search(code))


def _added(changes: Sequence[FileChange], pattern: re.Pattern[str]) -> int:
    return sum(_matching(change.added_lines, pattern) for change in changes)


def _deleted(changes: Sequence[FileChange], pattern: re.Pattern[str]) -> int:
    return sum(_matching(change.deleted_lines, pattern) for change in changes)


def _net(changes: Sequence[FileChange], pattern: re.Pattern[str]) -> int:
    return _added(changes, pattern) - _deleted(changes, pattern)


def _test_names(lines: Sequence[str]) -> frozenset[str]:
    return frozenset(match[1] or match[3] or match[4] for line in lines if (match := TEST_NAME_RE.match(line)))


def _removed_test_names(tests_before: Sequence[FileChange], collected_after: Sequence[FileChange]) -> tuple[str, ...]:
    deleted: Final = _test_names(tuple(line for change in tests_before for line in change.deleted_lines))
    added: Final = _test_names(tuple(line for change in collected_after for line in change.added_lines))
    return tuple(sorted(deleted - added))


def _moved_out_of_tests(changes: Sequence[FileChange], rules: Rules) -> tuple[str, ...]:
    return tuple(change.previous_path or change.path for change in changes if rules.leaves_test_collection(change))


def _module_files(declaring_path: str, module: RustModule, rules: Rules) -> tuple[str, ...]:
    directory, filename = posixpath.split(declaring_path)
    if module.path is not None:
        return (posixpath.normpath(posixpath.join(directory, module.path)),)
    stem: Final = posixpath.splitext(filename)[0]
    owns_directory: Final = stem == "mod" or rules.collects(declaring_path)
    parent: Final = directory if owns_directory else posixpath.join(directory, stem)
    return posixpath.join(parent, f"{module.name}.rs"), posixpath.join(parent, module.name, "mod.rs")


def _declared_files(declaring_path: str, modules: frozenset[RustModule], rules: Rules) -> Iterator[str]:
    return chain.from_iterable(_module_files(declaring_path, module, rules) for module in modules)


def _base_declared(rust_files: Sequence[tuple[FileChange, RustFile]], rules: Rules) -> frozenset[str]:
    return frozenset(
        chain.from_iterable(
            _declared_files(change.previous_path or change.path, rust.before.modules, rules)
            for change, rust in rust_files
        )
    )


def _head_declared(rust_files: Sequence[tuple[FileChange, RustFile]], rules: Rules) -> frozenset[str]:
    return frozenset(
        chain.from_iterable(_declared_files(change.path, rust.after.modules, rules) for change, rust in rust_files)
    )


def _rust_files(changes: Sequence[FileChange]) -> tuple[tuple[FileChange, RustFile], ...]:
    return tuple((change, change.rust) for change in changes if change.rust is not None)


def _lost_modules(changes: Sequence[FileChange], rules: Rules) -> tuple[LostModule, ...]:
    rust_files: Final = _rust_files(changes)
    head_declared: Final = _head_declared(rust_files, rules)
    touched: Final = frozenset(
        chain.from_iterable((change.path, change.previous_path or change.path) for change in changes)
    )
    candidates: Final = chain.from_iterable(_declared_modules(change, rust, rules) for change, rust in rust_files)
    return tuple(lost for lost in candidates if head_declared.isdisjoint(lost.files) and touched.isdisjoint(lost.files))


def _declared_modules(change: FileChange, rust: RustFile, rules: Rules) -> Iterator[LostModule]:
    declaring: Final = change.previous_path or change.path
    return (LostModule(change.path, module, _module_files(declaring, module, rules)) for module in rust.before.modules)


def _compiled_after(
    change: FileChange, rust: RustFile, rules: Rules, base_declared: frozenset[str], head_declared: frozenset[str]
) -> bool:
    if rules.collects(change.path) or change.path in head_declared:
        return True
    return rust.kept_in_place and change.path not in base_declared


def _test_modules(modules: frozenset[str], path: str, rules: Rules) -> frozenset[str]:
    return modules if rules.test_files.matches(path) else modules & RUST_TEST_MODULE_NAMES


def _lost_test_module(lost: LostModule, rules: Rules) -> bool:
    return rules.test_files.matches(lost.declaring_path) or lost.module.name in RUST_TEST_MODULE_NAMES


@dataclass(frozen=True, slots=True)
class RustTestDelta:
    net: int
    removed_names: frozenset[str]
    newly_gated: int
    lost_modules: int
    net_asserts: int


def _rust_test_delta(changes: Sequence[FileChange], rules: Rules) -> RustTestDelta:
    rust_files: Final = _rust_files(changes)
    base_declared: Final = _base_declared(rust_files, rules)
    head_declared: Final = _head_declared(rust_files, rules)
    before: Final = tuple(chain.from_iterable((*rust.before.tests, *rust.orphaned) for _, rust in rust_files))
    after: Final = tuple(
        chain.from_iterable(
            rust.after.tests
            for change, rust in rust_files
            if _compiled_after(change, rust, rules, base_declared, head_declared)
        )
    )
    gated_before: Final = frozenset(test.name for test in before if test.gated)
    gated_after: Final = frozenset(test.name for test in after if test.gated)
    newly_gated_modules: Final = sum(
        len(
            _test_modules(rust.after.gated_modules, change.path, rules)
            - _test_modules(rust.before.gated_modules, change.path, rules)
        )
        for change, rust in rust_files
    )
    return RustTestDelta(
        net=len(after) - len(before),
        removed_names=frozenset(test.name for test in before) - frozenset(test.name for test in after),
        newly_gated=len(gated_after - gated_before) + newly_gated_modules,
        lost_modules=sum(1 for lost in _lost_modules(changes, rules) if _lost_test_module(lost, rules)),
        net_asserts=sum(rust.after.asserts - rust.before.asserts for _, rust in rust_files),
    )


def tests_factor(changes: Sequence[FileChange], rules: Rules) -> Factor:
    test_changes: Final = tuple(change for change in changes if rules.test_files.matches(change.path))
    non_rust_test_changes: Final = tuple(change for change in test_changes if not change.path.endswith(".rs"))
    moved_out: Final = _moved_out_of_tests(changes, rules)
    tests_before: Final = tuple(
        change
        for change in changes
        if rules.test_files.matches(change.previous_path or change.path) and not change.path.endswith(".rs")
    )
    collected_after: Final = tuple(
        change for change in changes if rules.collects_test(change.path) and not change.path.endswith(".rs")
    )
    rust: Final = _rust_test_delta(changes, rules)
    net_tests: Final = _added(collected_after, TEST_DEF_RE) - _deleted(tests_before, TEST_DEF_RE) + rust.net
    removed_names: Final = tuple(
        sorted(frozenset(_removed_test_names(tests_before, collected_after)) | rust.removed_names)
    )
    removed: Final = max(-net_tests, len(removed_names))
    net_skips: Final = _net(non_rust_test_changes, SKIP_RE) + rust.newly_gated
    silenced: Final = sum(
        max(_net((change,), SKIP_CALL_RE), 0) for change in test_changes if _net((change,), TEST_DEF_RE) <= 0
    )
    net_asserts: Final = _net(non_rust_test_changes, ASSERT_RE) + rust.net_asserts
    net_classes: Final = _added(collected_after, TEST_CLASS_RE) - _deleted(tests_before, TEST_CLASS_RE)
    production_changed: Final = any(rules.is_production(change) for change in changes)
    if removed > 0:
        named: Final = f": {_listed(removed_names)}" if removed_names else ""
        return Factor("tests", "high", f"{removed} test(s) removed{named}")
    if moved_out:
        return Factor(
            "tests",
            "high",
            f"{len(moved_out)} test file(s) moved to another folder or out of test collection: {_listed(moved_out)}",
        )
    if net_classes < 0:
        return Factor("tests", "high", f"{-net_classes} test class(es) removed or renamed")
    if rust.lost_modules > 0:
        return Factor("tests", "high", f"{rust.lost_modules} Rust test module declaration(s) removed")
    if net_skips > 0:
        return Factor("tests", "high", f"{net_skips} skip marker(s) added")
    if silenced > 0:
        return Factor("tests", "high", f"{silenced} skip call(s) added to existing tests")
    if net_asserts < 0:
        return Factor("tests", "high", f"{-net_asserts} assertion(s) removed")
    if not production_changed:
        return Factor("tests", "low", "no production code changed")
    if net_tests > 0:
        return Factor("tests", "low", f"{net_tests} test(s) added")
    if test_changes:
        return Factor("tests", "medium", "tests edited, none added")
    return Factor("tests", "medium", "production code changed with no test touched")


def author_factor(changes: Sequence[FileChange], author: str, from_fork: bool, rules: Rules) -> Factor:
    if from_fork:
        return Factor("author", "high", f"`{author}` from a fork")
    if author in rules.config.authors.low:
        return Factor("author", "low", f"`{author}` opened it on an internal branch")
    if not any(rules.is_production(change) for change in changes):
        return Factor(
            "author", "low", f"`{author}` opened it by hand, but it changes only docs, tests, or model map rows"
        )
    return Factor("author", "medium", f"`{author}` opened it by hand on an internal branch")


def classify(changes: Sequence[FileChange], author: str, from_fork: bool, rules: Rules) -> Verdict:
    factors: Final = (
        paths_factor(changes, rules),
        modules_factor(changes, rules),
        size_factor(changes, rules),
        tests_factor(changes, rules),
        author_factor(changes, author, from_fork, rules),
    )
    return Verdict(highest(tuple(factor.tier for factor in factors)), factors)


def _json_object(text: str | None) -> Mapping[str, object] | None:
    if text is None:
        return None
    try:
        return MappingProxyType(JSON_OBJECT.validate_json(text))
    except ValidationError:
        return None


def _costs(row: object) -> frozenset[tuple[str, str]]:
    try:
        fields: Final = JSON_OBJECT.validate_python(row)
    except ValidationError:
        return frozenset()
    return frozenset((key, repr(value)) for key, value in fields.items() if "cost" in key)


def _without_cross_region_prefix(name: str, regions: frozenset[str]) -> str:
    prefix, slash, last = name.rpartition("/")
    region, dot, profiled = last.partition(".")
    return f"{prefix}{slash}{profiled}" if dot and region in regions else name


def _fallback_keys(key: str, regions: frozenset[str]) -> frozenset[str]:
    parts: Final = tuple(key.split("/"))
    dropped: Final = frozenset("/".join(parts[:index] + parts[index + 1 :]) for index in range(len(parts) - 1))
    shorter: Final = dropped | frozenset((key, parts[-1], DATE_SUFFIX_RE.sub("", key)))
    return (shorter | frozenset(_without_cross_region_prefix(name, regions) for name in shorter)) - frozenset((key,))


def _reprices(key: str, head: Mapping[str, object], base: Mapping[str, object], regions: frozenset[str]) -> bool:
    costs: Final = _costs(head[key])
    return any(_costs(base[fallback]) != costs for fallback in _fallback_keys(key, regions) if fallback in base)


def rewritten_rows(base_text: str | None, head_text: str | None, regions: frozenset[str]) -> str | None:
    if base_text is None:
        return None
    base: Final = _json_object(base_text)
    head: Final = _json_object(head_text)
    if base is None or head is None:
        return "not a JSON object on both sides"
    rewritten: Final = sum(1 for key, value in base.items() if key not in head or head[key] != value)
    repriced: Final = sum(1 for key in head if key not in base and _reprices(key, head, base, regions))
    notes: Final = tuple(
        note
        for count, note in (
            (rewritten, f"{rewritten} existing row(s) changed or removed"),
            (repriced, f"{repriced} new row(s) change the price a name that already resolves gets"),
        )
        if count
    )
    return "; ".join(notes) or None


def with_guards(
    changes: Sequence[FileChange], rules: Rules, base: str, head: str, read_file: ReadFile
) -> tuple[FileChange, ...]:
    guarded: Final = tuple(_guarded(change, rules, base, head, read_file) for change in changes)
    return _with_orphaned_tests(guarded, rules, base, read_file)


def _orphaned_tests(
    files: tuple[str, ...], rules: Rules, base: str, read_file: ReadFile, seen: frozenset[str]
) -> tuple[RustTest, ...]:
    found: Final = next(
        ((path, text) for path in files if path not in seen and (text := read_file(base, path)) is not None), None
    )
    if found is None:
        return ()
    path, text = found
    source: Final = rust_source(text)
    nested: Final = (
        _orphaned_tests(_module_files(path, module, rules), rules, base, read_file, seen | {path})
        for module in source.modules
    )
    return (*source.tests, *chain.from_iterable(nested))


def _with_orphaned_tests(
    changes: tuple[FileChange, ...], rules: Rules, base: str, read_file: ReadFile
) -> tuple[FileChange, ...]:
    lost: Final = _lost_modules(changes, rules)
    return tuple(
        _with_orphans(
            change, tuple(item for item in lost if item.declaring_path == change.path), rules, base, read_file
        )
        for change in changes
    )


def _with_orphans(
    change: FileChange, lost: tuple[LostModule, ...], rules: Rules, base: str, read_file: ReadFile
) -> FileChange:
    if change.rust is None:
        return change
    orphaned: Final = tuple(
        chain.from_iterable(_orphaned_tests(item.files, rules, base, read_file, frozenset()) for item in lost)
    )
    return replace(change, rust=replace(change.rust, orphaned=orphaned))


def _guarded(change: FileChange, rules: Rules, base: str, head: str, read_file: ReadFile) -> FileChange:
    with_rust: Final = _with_rust_tests(change, base, head, read_file)
    check: Final = rules.rewrite_check(change.path)
    if check is None:
        return with_rust
    reason: Final = check(read_file(base, change.previous_path or change.path), read_file(head, change.path))
    return with_rust if reason is None else replace(with_rust, guarded_rewrite=reason)


def _with_rust_tests(change: FileChange, base: str, head: str, read_file: ReadFile) -> FileChange:
    previous: Final = change.previous_path or change.path
    if not (previous.endswith(".rs") or change.path.endswith(".rs")):
        return change
    base_text: Final = read_file(base, previous) if previous.endswith(".rs") else None
    head_text: Final = read_file(head, change.path) if change.path.endswith(".rs") else None
    rust: Final = RustFile(
        before=rust_source(base_text or ""),
        after=rust_source(head_text or ""),
        kept_in_place=change.previous_path is None and base_text is not None,
    )
    return replace(change, rust=rust)


@dataclass(frozen=True, slots=True)
class _RustScan:
    tests: tuple[RustTest, ...] = ()
    modules: frozenset[RustModule] = frozenset()
    gated_modules: frozenset[str] = frozenset()
    attributes: tuple[str, ...] = ()
    attribute_path: str | None = None
    open_brackets: int = 0
    file_gated: bool = False
    depth: int = 0
    gated_depths: tuple[int, ...] = ()


def _bracket_balance(line: str) -> int:
    return line.count("[") - line.count("]")


def _rust_code(text: str) -> str:
    return RUST_NON_CODE_RE.sub(lambda literal: NON_NEWLINE_RE.sub(" ", literal[0]), text)


def _scan_rust_line(scan: _RustScan, lines: tuple[str, str]) -> _RustScan:
    code, raw = lines
    line: Final = code.strip()
    depth: Final = scan.depth + line.count("{") - line.count("}")
    scanned: Final = _scan_rust_item(scan, line, raw.strip())
    return replace(scanned, depth=depth, gated_depths=tuple(inner for inner in scanned.gated_depths if inner <= depth))


def _path_attribute(raw: str) -> str | None:
    match: Final = RUST_PATH_ATTRIBUTE_RE.match(raw)
    return match[1] if match else None


def _consumed(scan: _RustScan) -> _RustScan:
    return replace(scan, attributes=(), attribute_path=None)


def _scan_rust_item(scan: _RustScan, line: str, raw: str) -> _RustScan:
    if scan.open_brackets > 0:
        joined: Final = (*scan.attributes[:-1], f"{scan.attributes[-1]} {line}")
        return replace(scan, attributes=joined, open_brackets=scan.open_brackets + _bracket_balance(line))
    if line.startswith("#!["):
        return replace(scan, file_gated=scan.file_gated or bool(RUST_GATE_RE.match(line)))
    if line.startswith("#["):
        return replace(
            scan,
            attributes=(*scan.attributes, line),
            attribute_path=_path_attribute(raw) or scan.attribute_path,
            open_brackets=_bracket_balance(line),
        )
    if not line:
        return scan
    gated: Final = (
        scan.file_gated
        or bool(scan.gated_depths)
        or any(RUST_GATE_RE.match(attribute) for attribute in scan.attributes)
    )
    module: Final = RUST_MOD_RE.match(line)
    if module is not None:
        return _declare_rust_module(_consumed(scan), module[1], module[2] == "{", gated, scan.attribute_path)
    function: Final = RUST_FN_RE.match(line)
    if function is None or not any(RUST_TEST_ATTRIBUTE_RE.match(attribute) for attribute in scan.attributes):
        return _consumed(scan)
    return replace(_consumed(scan), tests=(*scan.tests, RustTest(function[1], gated)))


def _declare_rust_module(scan: _RustScan, name: str, inline: bool, gated: bool, path: str | None) -> _RustScan:
    if inline:
        return replace(scan, gated_depths=(*scan.gated_depths, scan.depth + 1)) if gated else scan
    return replace(
        scan,
        modules=scan.modules | {RustModule(name, path)},
        gated_modules=scan.gated_modules | {name} if gated else scan.gated_modules,
    )


def rust_source(text: str) -> RustSource:
    code: Final = _rust_code(text)
    scan: Final = reduce(_scan_rust_line, zip(code.splitlines(), text.splitlines()), _RustScan())
    return RustSource(
        tests=scan.tests,
        modules=scan.modules,
        gated_modules=scan.gated_modules,
        asserts=len(RUST_ASSERT_RE.findall(code)),
    )


def git_show(repo: Path, rev: str, path: str) -> str | None:
    completed: Final = subprocess.run(
        ("git", "show", f"{rev}:{path}"),
        cwd=repo,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return completed.stdout if completed.returncode == 0 else None


def git_diff(repo: Path, base: str, head: str) -> str:
    completed: Final = subprocess.run(
        ("git", "-c", "core.quotePath=false", "diff", "--find-renames", "--no-ext-diff", "-U0", base, head),
        cwd=repo,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return completed.stdout


def build_parser() -> argparse.ArgumentParser:
    parser: Final = argparse.ArgumentParser(description="Compute a pull request's floor risk tier from its diff")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--author", required=True)
    parser.add_argument("--from-fork", action="store_true")
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--json-out", type=Path)
    return parser


class CliArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    config: Path
    base: str
    head: str
    author: str
    from_fork: bool
    repo: Path
    json_out: Path | None


def main(argv: Sequence[str] | None = None) -> int:
    args: Final = CliArgs.model_validate(vars(build_parser().parse_args(argv)))
    rules: Final = Rules.from_config(load_config(args.config))
    changes: Final = with_guards(
        parse_diff(git_diff(args.repo, args.base, args.head)),
        rules,
        args.base,
        args.head,
        lambda rev, path: git_show(args.repo, rev, path),
    )
    verdict: Final = classify(changes, args.author, args.from_fork, rules)
    if args.json_out is not None:
        args.json_out.write_text(verdict.to_json(), encoding="utf-8")
    sys.stdout.write(verdict.summary_markdown())
    return 0


if __name__ == "__main__":
    sys.exit(main())
