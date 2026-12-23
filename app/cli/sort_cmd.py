"""sort subcommand: sort a RimWorld mod list without the GUI."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import click
import networkx as nx

from app.cli.headless import (
    create_context,
    default_mods_config_path,
    read_package_ids,
)
from app.controllers.sort_controller import Sorter
from app.services.import_export_service import ImportExportService
from app.utils.constants import SortMethod
from app.utils.schema import generate_rimworld_mods_list
from app.utils.xml import json_to_xml_write


def _resolve_sort_method(value: str | None) -> SortMethod:
    if value is None:
        return SortMethod.TOPOLOGICAL
    normalized = value.lower()
    if normalized == "topological":
        return SortMethod.TOPOLOGICAL
    if normalized == "alphabetical":
        return SortMethod.ALPHABETICAL
    raise click.BadParameter(f"Unknown sorting algorithm: {value}")


@click.command("sort")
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
    help="Mod list to sort (ModsConfig.xml, .rml, .rws or RimSort JSON). "
    "Defaults to the instance's ModsConfig.xml.",
)
@click.option(
    "--algorithm",
    "-a",
    type=click.Choice(["topological", "alphabetical"], case_sensitive=False),
    default=None,
    help="Sorting algorithm. Defaults to the instance's sorting_algorithm setting.",
)
@click.option(
    "--output",
    "-o",
    "output_path",
    type=click.Path(dir_okay=False, path_type=Path),
    default=None,
    help="Write the sorted list as a ModsConfig.xml-format file.",
)
@click.option(
    "--save",
    is_flag=True,
    help="Write the sorted list back to the instance's ModsConfig.xml.",
)
@click.option(
    "--json",
    "as_json",
    is_flag=True,
    help="Emit a JSON result object to stdout instead of one package ID per line.",
)
@click.option("--verbose", "-v", is_flag=True, help="Show debug logging on stderr.")
def sort_cmd(
    instance_name: str | None,
    input_path: Path | None,
    algorithm: str | None,
    output_path: Path | None,
    save: bool,
    as_json: bool,
    verbose: bool,
) -> None:
    """Sort active mods and print the resulting load order.

    The sorted package IDs are printed to stdout (one per line by default).
    Nothing is written unless --output or --save is passed.

    Examples:

    \b
      rimsort sort                    # preview the sorted load order
      rimsort sort --save             # sort and write ModsConfig.xml
      rimsort sort -i list.rml -o sorted.xml
      rimsort sort --json
    """
    ctx = create_context(instance_name, verbose)
    settings = ctx.settings
    metadata = ctx.metadata

    source_path = input_path or default_mods_config_path(ctx.instance)
    package_ids = read_package_ids(source_path)

    active_paths, _inactive, duplicate_mods, missing_mods = (
        metadata.get_mods_from_list(package_ids)
    )

    for package_id in missing_mods:
        click.echo(f"warning: mod not installed: {package_id}", err=True)

    compiled_data = metadata.compile(
        use_moddependencies_as_loadTheseBefore=settings.use_moddependencies_as_loadTheseBefore,
        use_alternative_package_ids=settings.use_alternative_package_ids_as_satisfying_dependencies,
    )

    sort_method = (
        _resolve_sort_method(algorithm)
        if algorithm is not None
        else SortMethod(settings.sorting_algorithm)
    )
    sorter = Sorter(
        sort_method,
        compiled_data=compiled_data,
        mods_metadata=metadata.mods_metadata,
        active_mod_paths=set(active_paths),
    )

    cycles: list[list[str]] = []
    for graph in sorter.generate_dependency_graphs():
        cycles.extend(nx.simple_cycles(nx.DiGraph(graph)))
    if cycles:
        for cycle in cycles:
            loop = " -> ".join([*cycle, cycle[0]])
            click.echo(f"circular dependency: {loop}", err=True)
        raise click.ClickException("Could not sort: circular dependency detected.")

    success, sorted_paths = sorter.sort()
    if not success:
        raise click.ClickException("Sorting failed.")

    service = ImportExportService(metadata, settings)
    sorted_ids = service.collect_active_mods(sorted_paths, duplicate_mods).active_mods

    missing_deps = metadata.get_missing_dependencies(set(active_paths))
    for package_id, deps in sorted(missing_deps.items()):
        for dep in sorted(deps):
            click.echo(
                f"warning: {package_id} depends on inactive/missing {dep}", err=True
            )

    saved_path: str | None = None
    if save:
        if not ctx.instance.config_folder:
            raise click.ClickException(
                f"Instance '{ctx.instance.name}' has no config folder configured."
            )
        saved_path = service.save_to_mods_config(sorted_ids)
        if not Path(saved_path).is_file():
            raise click.ClickException(f"Failed to write {saved_path}")
        click.echo(f"Saved {len(sorted_ids)} mods to {saved_path}", err=True)

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        data = generate_rimworld_mods_list(metadata.game_version, sorted_ids)
        try:
            json_to_xml_write(data, str(output_path), raise_errs=True)
        except Exception as exc:
            raise click.ClickException(
                f"Failed to write {output_path}: {exc}"
            ) from exc
        click.echo(f"Wrote {len(sorted_ids)} mods to {output_path}", err=True)

    if as_json:
        payload = {
            "input": str(source_path),
            "algorithm": sort_method.value,
            "sorted": sorted_ids,
            "changed": sorted_ids != package_ids,
            "missing_mods": sorted(missing_mods),
            "missing_dependencies": {
                pid: sorted(deps) for pid, deps in sorted(missing_deps.items())
            },
            "saved": saved_path,
            "output": str(output_path) if output_path is not None else None,
        }
        json.dump(payload, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        for package_id in sorted_ids:
            click.echo(package_id)
