"""
Main CLI entry point for RimSort.

This module defines the Click command group and registers all subcommands.
"""

import click

from app.cli.build_db import build_db
from app.cli.check_cmd import check_cmd
from app.cli.list_cmd import list_cmd
from app.cli.sort_cmd import sort_cmd
from app.utils.app_info import AppInfo


@click.group()
@click.version_option(version=AppInfo().app_version, prog_name="RimSort")
def cli() -> None:
    """RimSort - RimWorld mod manager CLI

    Headless tools for managing RimWorld mods, building databases, and more.

    Global flags (processed before CLI):
      --disable-updater    Disable automatic update checks (same as RIMSORT_DISABLE_UPDATER env var)
    """


# Register subcommands
cli.add_command(build_db)
cli.add_command(sort_cmd)
cli.add_command(list_cmd)
cli.add_command(check_cmd)


if __name__ == "__main__":
    cli()
