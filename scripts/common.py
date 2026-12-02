"""scripts/common: land an allow-list of e-arkhetypo common's `e_infra` files under `earbiter`, imports rerooted.

The rewrite is e-taxis' (`scripts/materialize.py`): libcst touches import nodes only — `e_infra.<section>` becomes
`earbiter.<section>`, `unit.e_infra` becomes `unit.earbiter` — and every result is re-parsed with `ast` and scanned
for leftovers. e-arbiter takes files, never whole sections: the lists below are the contract. A file absent from them
never lands; a file they name that upstream lost fails the run. `make common` writes the tree and the manifest;
`make common-check` regenerates into a temporary tree and diffs, so both modes run one generation path.
"""

import argparse
import ast
import filecmp
import json
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Final

import libcst as cst

if TYPE_CHECKING:
    from collections.abc import Sequence

ROOT: Final[Path] = Path(__file__).resolve().parents[1]
PACKAGE: Final[str] = "earbiter"
SECTIONS: Final[frozenset[str]] = frozenset({"engines", "infra", "ops", "ports", "processors", "providers"})
MANIFEST: Final[Path] = Path(f"src/{PACKAGE}/.materialized.json")
### the floor e-arbiter shares with every house project, relative to `e_infra/`; a step that needs more adds it here. `infra/config/infra.py` stays home:
### upstream it pulls the whole crypto stack for one `Env` enum the logger reads.
FILES: Final[tuple[str, ...]] = (
    "infra/config/base.py",
    "infra/logger.py",
    "infra/proxy.py",
)
### what common proves, e-arbiter re-proves: the floor's own tests, mirrored under tests/unit/earbiter. Out:
### `infra/test_errors.py` walks `src/e_infra` by a spelled path and module names — it proves common's tree, not ours.
TESTS: Final[tuple[str, ...]] = (
    "infra/config/test_base.py",
    "infra/test_logger.py",
    "infra/test_proxy.py",
)


##### REWRITE #####
def _parts(name: cst.BaseExpression) -> list[str] | None:
    """A dotted name as its segments; None when the node is not a plain dotted expression."""
    match name:
        case cst.Name(value=only):
            return [only]
        case cst.Attribute(value=inner, attr=cst.Name(value=tail)):
            return None if (prefix := _parts(inner)) is None else [*prefix, tail]
        case _:
            return None


def _dotted(parts: Sequence[str]) -> cst.BaseExpression:
    """The left-nested libcst attribute chain spelling `parts`."""
    match parts:
        case [only]:
            return cst.Name(only)
        case [*init, last]:
            return cst.Attribute(value=_dotted(init), attr=cst.Name(last))
        case _:
            msg = "empty dotted name"
            raise ValueError(msg)


def _reroot(name: cst.BaseExpression) -> cst.BaseExpression:
    """`e_infra.<section>...` → `earbiter.<section>...`, `unit.e_infra...` → `unit.earbiter...`; the rest untouched."""
    match _parts(name):
        case ["e_infra", section, *rest] if section in SECTIONS:
            return _dotted([PACKAGE, section, *rest])
        case ["unit", "e_infra", *rest]:
            return _dotted(["unit", PACKAGE, *rest])
        case _:
            return name


class _Reroot(cst.CSTTransformer):
    """Import statements only: docstrings keep naming the source of truth verbatim."""

    def leave_Import(self, original_node: cst.Import, updated_node: cst.Import) -> cst.Import:  # noqa: N802, ARG002
        match updated_node.names:
            case cst.ImportStar():
                return updated_node
            case aliases:
                return updated_node.with_changes(names=[a.with_changes(name=_reroot(a.name)) for a in aliases])

    def leave_ImportFrom(  # noqa: N802
        self,
        original_node: cst.ImportFrom,  # noqa: ARG002
        updated_node: cst.ImportFrom,
    ) -> cst.ImportFrom:
        match updated_node.module:
            case None:
                return updated_node
            case module:
                return updated_node.with_changes(module=_reroot(module))


def _leftover(node: ast.AST) -> int | None:
    """The line of an import that still names `e_infra`; None for anything else."""
    match node:
        case (
            ast.ImportFrom(module=str() as module, lineno=line)
            | ast.Import(names=[ast.alias(name=module), *_], lineno=line)
        ):
            return line if "e_infra" in module.split(".") else None
        case _:
            return None


def rewrite(text: str, path: str) -> str:
    """One file rewritten structurally, then validated: parseable, free of `e_infra` imports."""
    out = cst.parse_module(text).visit(_Reroot()).code
    match [line for node in ast.walk(ast.parse(out, filename=path)) if (line := _leftover(node)) is not None]:
        case []:
            return out
        case lines:
            msg = f"{path}: e_infra imports survive the rewrite at lines {lines}"
            raise SystemExit(msg)


##### MATERIALIZATION #####
def _plan(common: Path) -> dict[Path, str]:
    """Every destination path with its rewritten text; a listed file upstream lost fails here."""
    pairs = [
        *((common / "src/e_infra" / rel, Path(f"src/{PACKAGE}") / rel) for rel in FILES),
        *((common / "tests/unit/e_infra" / rel, Path(f"tests/unit/{PACKAGE}") / rel) for rel in TESTS),
    ]
    match [str(src) for src, _ in pairs if not src.is_file()]:
        case []:
            return {dst: rewrite(src.read_text(), str(src)) for src, dst in pairs}
        case lost:
            msg = f"listed but absent upstream: {lost}"
            raise SystemExit(msg)


def _write(root: Path, plan: dict[Path, str]) -> None:
    for dst, text in plan.items():
        (root / dst).parent.mkdir(parents=True, exist_ok=True)
        (root / dst).write_text(text)
    (root / MANIFEST).parent.mkdir(parents=True, exist_ok=True)
    (root / MANIFEST).write_text(json.dumps(sorted(map(str, plan)), indent=2) + "\n")


def _drift(plan: dict[Path, str]) -> list[str]:
    """Paths whose committed copy differs from a fresh generation."""
    with tempfile.TemporaryDirectory() as tmp:
        _write(Path(tmp), plan)
        return [
            str(rel)
            for rel in [*plan, MANIFEST]
            if not (ROOT / rel).is_file() or not filecmp.cmp(Path(tmp) / rel, ROOT / rel, shallow=False)
        ]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("common", type=Path, help="e-arkhetypo's projects/python/common at the pinned ref")
    parser.add_argument("--check", action="store_true", help="fail on drift instead of writing")
    args = parser.parse_args(argv)
    plan = _plan(args.common)
    match (args.check, _drift(plan) if args.check else []):
        case (False, _):
            _write(ROOT, plan)
            print(f"materialized {len(plan)} files from {args.common}")
        case (True, []):
            print("common in sync")
        case (True, drifted):
            print("drift from common:", *drifted, sep="\n  ", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
