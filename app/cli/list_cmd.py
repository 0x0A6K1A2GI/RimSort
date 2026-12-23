"""list subcommand: list active or installed RimWorld mods."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import click

from app.cli.headless import (
    create_context,
    default_mods_config_path,
    mod_display_name,
    mod_package_id,
    read_package_ids,
)
from app.models.metadata.metadata_structure import AboutXmlMod


@click.command("list")
@click.option(
    "--instance",
    "instance_name",
    default=None,
    help="RimSort instance name (default: current instance in settings.json).",
)
@click.option(
    "--input",
    "-i",
    "input_path",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    default=None,
    help="Mod list to read active mods from. Defaults to the instance's ModsConfig.xml.",
)
@click.option(
    "--all",
    "show_all",
    is_flag=True,
    help="List every discovered mod instead of only active mods.",
)
@click.option(
    "--json",
    "as_json",
    is_flag=True,
    help="Emit JSON to stdout instead of TSV.",
)
@click.option("--verbose", "-v", is_flag=True, help="Show debug logging on stderr.")
def list_cmd(
    instance_name: str | None,
    input_path: Path | None,
    show_all: bool,
    as_json: bool,
    verbose: bool,
) -> None:
    """List mods in load order or all discovered mods.

    By default prints the active mods from ModsConfig.xml as TSV:
    index, package ID, name. With --all prints all discovered mods:
    status (active/inactive), package ID, name, type, path.

    Examples:

    \b
      rimsort list
      rimsort list --all
      rimsort list --json
    """
    ctx = create_context(instance_name, verbose)
    metadata = ctx.metadata

    if show_all:
        active_paths: set[str] = set()
        config_path = input_path or default_mods_config_path(ctx.instance)
        if config_path.is_file():
            package_ids = read_package_ids(config_path)
            active_paths = set(metadata.get_mods_from_list(package_ids)[0])

        rows = []
        for path, mod in metadata.mods_metadata.items():
            if not isinstance(mod, AboutXmlMod):
                continue
            rows.append(
                {
                    "package_id": str(mod.package_id),
                    "name": mod_display_name(metadata, path),
                    "type": mod.mod_type.value,
                    "path": path,
                    "active": path in active_paths,
                }
            )
        rows.sort(key=lambda row: (row["name"].lower(), row["package_id"].lower()))
        if as_json:
            json.dump(rows, sys.stdout, indent=2)
            sys.stdout.write("\n")
            return
        for row in rows:
            status = "active" if row["active"] else "inactive"
            click.echo(
                "\t".join(
                    [
                        status,
                        row["package_id"],
                        row["name"],
                        row["type"],
                        row["path"],
                    ]
                )
            )
        return

    source_path = input_path or default_mods_config_path(ctx.instance)
    package_ids = read_package_ids(source_path)
    active_paths, _inactive, _duplicates, missing_mods = metadata.get_mods_from_list(
        package_ids
    )
    for package_id in missing_mods:
        click.echo(f"warning: mod not installed: {package_id}", err=True)

    rows = [
        {
            "index": index,
            "package_id": mod_package_id(metadata, path),
            "name": mod_display_name(metadata, path),
            "path": path,
        }
        for index, path in enumerate(active_paths, start=1)
    ]
    if as_json:
        json.dump(rows, sys.stdout, indent=2)
        sys.stdout.write("\n")
        return
    for row in rows:
        click.echo(
            "\t".join([str(row["index"]), row["package_id"], row["name"], row["path"]])
        )
