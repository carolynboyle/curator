"""Export a form's current definition as explicit YAML.

Usage:
    python scripts/export_form.py ENTITY --view VIEW [options]

Example (the seanchaí search form):
    python scripts/export_form.py searches \\
        --view seanchai.v_search_detail \\
        --title Search \\
        --save-base /seanchai/searches \\
        --grid-refresh _refreshSearchesGrid \\
        --grid-update _updateSearchesRow \\
        --summary seanchai.search_summary \\
        --out src/curator/data/forms/searches.yaml

Builds the form exactly as the app does at startup (FieldKit, from the
database view and fieldkit_overrides.yaml), then writes it out with
curator.formdef. Without --out the YAML goes to stdout.

Needs a database connection the way the app does: the DBKIT_* environment
variables, or ~/.config/dev-utils/config.yaml. On the VPS, where the database
is only reachable inside Docker, run it in a one-off container from the app
image with this checkout mounted over it:

    docker compose run --rm \\
        -v "$PWD/src:/app/src" -v "$PWD/scripts:/app/scripts" \\
        app python scripts/export_form.py searches --view ...

Nothing in the app reads the file this writes. It only describes the form.
"""

import argparse
import asyncio
import sys
from pathlib import Path

from dbkit.connection import AsyncDBConnection
from dbkit.exceptions import DBKitError

from curator.config import ConfigManager
from curator.exceptions import CuratorError
from curator.formdef import ExportOptions, FormDefExporter
from curator.web.fieldkit import FieldKit

# The button preset panel.py uses for every detail form today.
DEFAULT_ACTIONS = "detail_panel"


def _parse_args(argv: list[str]) -> argparse.Namespace:
    """Parse the command line."""
    parser = argparse.ArgumentParser(
        description="Export a form's current definition as explicit YAML.",
    )
    parser.add_argument("entity", help="entity name, e.g. searches")
    parser.add_argument("--view", required=True,
                        help="schema-qualified detail view, e.g. seanchai.v_search_detail")
    parser.add_argument("--title", help="form title (default: the entity name)")
    parser.add_argument("--save-base", help="URL the form saves to, e.g. /seanchai/searches")
    parser.add_argument("--grid-refresh", help="name of the grid refresh function")
    parser.add_argument("--grid-update", help="name of the grid row-update function")
    parser.add_argument("--actions", default=DEFAULT_ACTIONS,
                        help="button preset in forms.yaml (default: %(default)s)")
    parser.add_argument("--summary",
                        help="dotted curator.yaml path of a summary widget, "
                             "e.g. seanchai.search_summary")
    parser.add_argument("--out", type=Path, help="write to this file instead of stdout")
    return parser.parse_args(argv)


def _build_options(args: argparse.Namespace, config: ConfigManager) -> ExportOptions:
    """Collect the wiring the FieldKit does not carry."""
    grid = {
        key: value
        for key, value in (("refresh", args.grid_refresh), ("update", args.grid_update))
        if value
    }

    summary = None
    if args.summary:
        section, _, key = args.summary.partition(".")
        summary = config.get(section, key)
        if not summary:
            raise CuratorError(f"No config found at {args.summary!r} in curator.yaml.")

    return ExportOptions(
        title=args.title,
        save_base=args.save_base,
        grid=grid,
        actions=args.actions,
        summary=summary,
        list_edit_tabs=config.get_section("list_edit_tabs").get(args.entity) or [],
        link_grid_tabs=config.get_section("link_grid_tabs").get(args.entity) or [],
    )


async def _export(args: argparse.Namespace) -> str:
    """Build the FieldKit for the view and return the YAML text."""
    options = _build_options(args, ConfigManager())
    async with AsyncDBConnection() as db:
        kit = await FieldKit.create(db, args.view)
    return FormDefExporter(kit, args.entity, options).dump()


def main(argv: list[str] = None) -> int:
    """Run the export. Returns the process exit code."""
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    try:
        text = asyncio.run(_export(args))
    except (CuratorError, DBKitError) as exc:
        print(f"export_form: {exc}", file=sys.stderr)
        return 1

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
        print(f"Wrote {args.out}")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
