"""Command line: argument parsing, project root detection, output and exit codes."""

import argparse
import sys
import traceback
from pathlib import Path

from tools.scaffold.config import plan_config
from tools.scaffold.context import plan_context
from tools.scaffold.errors import ScaffoldError
from tools.scaffold.names import ContextNames
from tools.scaffold.plan import ApplyError, Plan, apply

GATE = "uv run python -m tools.gate"


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        root = find_root(args.root)
        plan = Plan(root)
        if args.command == "context":
            names = ContextNames.parse(args.name, args.aggregate, args.prefix)
            url = plan_context(plan, names)
            headline = f"context {names.context!r} (aggregate {names.aggregate!r}, routes under {url})"
            next_step = (
                f"write the real fields and rules in app/contexts/{names.context}/domain/{names.aggregate}.py "
                f"(error codes in domain/errors.py), then run `{GATE}`."
            )
        else:
            component = plan_config(plan, args.name)
            headline = f"config component {args.name!r}"
            next_step = (
                f"replace the example field in {component}, keep .env.example and docs/environment.md in step, "
                f"create clients in app/config/lifespan.py if needed, then run `{GATE}`."
            )
        if not args.dry_run:
            apply(plan)
    except ScaffoldError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except ApplyError as error:
        print(f"error: writing failed ({error})", file=sys.stderr)
        if error.leftovers:
            print("error: these changes could not be undone; remove or restore them by hand:", file=sys.stderr)
            print("\n".join(f"  {item}" for item in error.leftovers), file=sys.stderr)
        else:
            print("error: every change made by this run was undone", file=sys.stderr)
        return 1
    except Exception:
        traceback.print_exc()
        print("error: unexpected failure before writing; nothing was written", file=sys.stderr)
        return 1
    _report(plan, headline, next_step, dry_run=args.dry_run)
    return 0


def find_root(explicit: Path | None) -> Path:
    """The project root: ``--root``, else the nearest directory up from cwd with pyproject.toml and app/."""

    def is_root(path: Path) -> bool:
        return (path / "pyproject.toml").is_file() and (path / "app").is_dir()

    if explicit is not None:
        if not is_root(explicit):
            raise ScaffoldError(f"--root {explicit} has no pyproject.toml and app/ directory")
        return explicit.resolve()
    cwd = Path.cwd().resolve()
    for path in (cwd, *cwd.parents):
        if is_root(path):
            return path
    raise ScaffoldError("no project root (a directory with pyproject.toml and app/) here or above; use --root")


def _report(plan: Plan, headline: str, next_step: str, *, dry_run: bool) -> None:
    created, updated = ("Would create", "Would update") if dry_run else ("Created", "Updated")
    lines = ["Dry run: nothing was written."] if dry_run else []
    lines.append(f"{created} {headline}:")
    lines += [f"  {path}" for path in plan.creates]
    for path, update in plan.updates.items():
        lines.append(f"{updated} {path}:")
        lines += [f"  + {line.strip()}" for line in update.added]
    lines += [f"Note: {note}" for note in plan.skipped]
    if not dry_run:
        lines.append(f"Next: {next_step}")
    print("\n".join(lines))


def _parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--dry-run", action="store_true", help="print what would change and write nothing")
    common.add_argument(
        "--root", type=Path, help="project root (default: nearest parent directory with pyproject.toml and app/)"
    )
    parser = argparse.ArgumentParser(prog="python -m tools.scaffold", description="Generate FastDDD code.")
    commands = parser.add_subparsers(dest="command", required=True)

    context = commands.add_parser("context", parents=[common], help="add a bounded context under app/contexts/")
    context.add_argument("name", help="snake_case context name, e.g. order or user_profile")
    context.add_argument("--aggregate", help="snake_case aggregate name (default: the context name)")
    context.add_argument("--prefix", help="router URL prefix (default: / + the context name in kebab-case)")

    config = commands.add_parser("config", parents=[common], help="add a settings component under app/config/")
    config.add_argument("name", help="snake_case component name, e.g. redis")
    return parser
