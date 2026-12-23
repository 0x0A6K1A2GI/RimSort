"""check subcommand: validate a RimWorld mod list for common problems."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import click
import networkx as nx

from app.cli.headless import (
    create_context,
    default_mods_config_path,
    mod_package_id,
    read_package_ids,
)
from app.models.metadata.metadata_structure import AboutXmlMod


@click.command("check")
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
    help="Mod list to check. Defaults to the instance's ModsConfig.xml.",
)
@click.option(
    "--json",
    "as_json",
    is_flag=True,
    help="Emit JSON to stdout instead of text.",
)
@click.option("--verbose", "-v", is_flag=True, help="Show debug logging on stderr.")
def check_cmd(
    instance_name: str | None,
    input_path: Path | None,
    as_json: bool,
    verbose: bool,
) -> None:
    """Check a mod list for missing mods, missing dependencies and conflicts.

    Exits with status 1 when errors are found (missing mods, missing
    dependencies, duplicate package IDs or circular dependencies).

    Examples:

    \b
      rimsort check
      rimsort check -i list.rml
      rimsort check --json
    """
    ctx = create_context(instance_name, verbose)
    settings = ctx.settings
    metadata = ctx.metadata

    source_path = input_path or default_mods_config_path(ctx.instance)
    package_ids = read_package_ids(source_path)
    active_paths, _inactive, duplicate_mods, missing_mods = (
        metadata.get_mods_from_list(package_ids)
    )

    active_package_ids = {
        mod_package_id(metadata, path)
        for path in active_paths
        if mod_package_id(metadata, path)
    }

    missing_deps = metadata.get_missing_dependencies(set(active_paths))

    compiled_data = metadata.compile(
        use_moddependencies_as_loadTheseBefore=settings.use_moddependencies_as_loadTheseBefore,
        use_alternative_package_ids=settings.use_alternative_package_ids_as_satisfying_dependencies,
    )
    active_graph = {
        pid: deps & active_package_ids
        for pid, deps in compiled_data.deps_graph.items()
        if pid in active_package_ids
    }
    cycles = [list(cycle) for cycle in nx.simple_cycles(nx.DiGraph(active_graph))]

    version_mismatches = sorted(
        mod_package_id(metadata, path)
        for path in active_paths
        if metadata.is_version_mismatch(path)
    )

    missing_mods_sorted = sorted(missing_mods)
    missing_deps_sorted = {
        pid: sorted(deps) for pid, deps in sorted(missing_deps.items())
    }
    duplicates_sorted = {
        pid: sorted(paths) for pid, paths in sorted(duplicate_mods.items())
    }

    issues = {
        "missing_mods": missing_mods_sorted,
        "missing_dependencies": missing_deps_sorted,
        "duplicate_mods": duplicates_sorted,
        "circular_dependencies": cycles,
    }
    has_errors = any(bool(value) for value in issues.values())

    if as_json:
        payload = {
            "input": str(source_path),
            "active_mods": len(active_paths),
            **issues,
            "version_mismatches": version_mismatches,
            "ok": not has_errors,
        }
        json.dump(payload, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        click.echo(f"Checked {source_path} ({len(active_paths)} active mods)")
        for pid in missing_mods_sorted:
            click.echo(f"ERROR missing mod: {pid}")
        for pid, deps in missing_deps_sorted.items():
            for dep in deps:
                click.echo(f"ERROR missing dependency: {pid} -> {dep}")
        for pid, paths in duplicates_sorted.items():
            click.echo(f"ERROR duplicate package id: {pid} ({', '.join(paths)})")
        for cycle in cycles:
            click.echo(
                "ERROR circular dependency: " + " -> ".join([*cycle, cycle[0]])
            )
        for pid in version_mismatches:
            click.echo(f"WARNING version mismatch: {pid}")
        if not has_errors:
            click.echo("No errors found.")

    if has_errors:
        click.get_current_context().exit(1)
