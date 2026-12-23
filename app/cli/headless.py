"""Shared headless bootstrap for CLI commands that work with mod lists."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

import click
from loguru import logger

from app.controllers.metadata_controller import MetadataController
from app.controllers.metadata_db_controller import AuxMetadataController
from app.models.instance import Instance
from app.models.metadata.metadata_structure import AboutXmlMod
from app.models.settings import Settings
from app.services.mod_list_parser import parse_mod_list_file
from app.utils.schema import ModsConfigStatus, read_mods_config
from app.utils.steam.steamcmd.wrapper import SteamcmdInterface


@dataclass
class HeadlessContext:
    settings: Settings
    metadata: MetadataController
    instance: Instance


def configure_logging(verbose: bool) -> None:
    """Route loguru output to stderr with a CLI-friendly default level."""
    logger.remove()
    logger.add(sys.stderr, level="DEBUG" if verbose else "ERROR")


def create_context(instance_name: str | None, verbose: bool) -> HeadlessContext:
    """Load settings and metadata for the selected RimSort instance."""
    configure_logging(verbose)

    settings = Settings()
    settings.load()

    if instance_name is not None:
        if instance_name not in settings.instances:
            available = ", ".join(sorted(settings.instances))
            raise click.ClickException(
                f"Unknown instance '{instance_name}'. Available: {available}"
            )
        settings.current_instance = instance_name

    instance = settings.instances[settings.current_instance]
    if not instance.game_folder:
        raise click.ClickException(
            f"Instance '{instance.name}' has no game folder configured."
        )
    if not Path(instance.game_folder).is_dir():
        raise click.ClickException(
            f"Game folder does not exist: {instance.game_folder}"
        )

    if SteamcmdInterface._instance is None:
        SteamcmdInterface.instance(
            instance.steamcmd_install_path, settings.steamcmd_validate_downloads
        )

    aux_db = AuxMetadataController.get_or_create_cached_instance(settings.aux_db_path)
    metadata = MetadataController.instance(
        settings=settings,
        get_active_instance=lambda: settings.instances[settings.current_instance],
        metadata_db_controller=aux_db,
    )
    metadata.refresh_metadata()

    return HeadlessContext(settings=settings, metadata=metadata, instance=instance)


def default_mods_config_path(instance: Instance) -> Path:
    if not instance.config_folder:
        raise click.ClickException(
            f"Instance '{instance.name}' has no config folder configured."
        )
    return Path(instance.config_folder) / "ModsConfig.xml"


def read_package_ids(path: Path) -> list[str]:
    """Read a mod list file (ModsConfig.xml, .rml, .rws or RimSort JSON)."""
    if not path.is_file():
        raise click.ClickException(f"Mod list file not found: {path}")
    if path.name.casefold() == "modsconfig.xml":
        config = read_mods_config(path)
        if config.status is ModsConfigStatus.MISSING:
            raise click.ClickException(f"Mod list file not found: {path}")
        if config.status is ModsConfigStatus.INVALID:
            raise click.ClickException(f"Could not read or validate: {path}")
        return list(config.package_ids)
    try:
        return parse_mod_list_file(path).package_ids
    except Exception as exc:
        raise click.ClickException(f"Could not read mod list {path}: {exc}") from exc


def mod_display_name(metadata: MetadataController, path: str) -> str:
    mod = metadata.mods_metadata.get(path)
    if isinstance(mod, AboutXmlMod) and isinstance(mod.name, str):
        return mod.name
    return "name error in mod about.xml"


def mod_package_id(metadata: MetadataController, path: str) -> str:
    mod = metadata.mods_metadata.get(path)
    if isinstance(mod, AboutXmlMod):
        return str(mod.package_id)
    return ""
