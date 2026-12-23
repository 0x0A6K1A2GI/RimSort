from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from app.controllers.metadata_controller import MetadataController
from app.controllers.metadata_db_controller import AuxMetadataController
from app.models.settings import Settings
from app.utils.steam.steamcmd.wrapper import SteamcmdInterface
from tests.game_layout_fixtures import make_game_install, make_mods_config


def _write_mod(folder: Path, package_id: str, rules: str = "") -> None:
    about = folder / "About"
    about.mkdir(parents=True)
    (about / "About.xml").write_text(
        f"<ModMetaData><name>{folder.name}</name><packageId>{package_id}</packageId>"
        f"<supportedVersions><li>1.7</li></supportedVersions>{rules}</ModMetaData>",
        encoding="utf-8",
    )


@pytest.fixture
def rimworld_env(tmp_path: Path) -> Path:
    install = make_game_install(tmp_path / "RimWorld", "linux")
    _write_mod(install.mods_path / "BaseMod", "test.basemod")
    _write_mod(
        install.mods_path / "DepMod",
        "test.depmod",
        "<loadAfter><li>test.basemod</li></loadAfter>"
        "<modDependencies><li><packageId>test.basemod</packageId>\n<displayName>BaseMod</displayName>\n<steamWorkshopUrl>https://example.com</steamWorkshopUrl>\n<downloadUrl>https://example.com</downloadUrl></li></modDependencies>",
    )
    config_dir = tmp_path / "Config"
    config_dir.mkdir()
    make_mods_config(
        config_dir / "ModsConfig.xml",
        ["test.depmod", "ludeon.rimworld", "test.basemod"],
    )

    settings = Settings()
    settings.load()
    instance = settings.instances[settings.current_instance]
    instance.game_folder = str(install.launch_location)
    instance.config_folder = str(config_dir)
    instance.local_folder = str(install.mods_path)
    instance.workshop_folder = str(tmp_path / "workshop")
    instance.steamcmd_install_path = str(tmp_path / "steamcmd")
    instance.steamcmd_ignore = True
    instance.steam_client_integration = False
    settings.save()

    from app.utils.app_info import AppInfo

    AppInfo().settings_backups_folder.mkdir(parents=True, exist_ok=True)

    MetadataController._instance = None
    SteamcmdInterface._instance = None
    AuxMetadataController._instances.clear()
    yield tmp_path
    MetadataController._instance = None
    SteamcmdInterface._instance = None
    AuxMetadataController._instances.clear()


def _invoke(args: list[str]):
    from app.cli.main import cli

    return CliRunner().invoke(cli, args)


def test_sort_prints_sorted_ids(rimworld_env: Path) -> None:
    result = _invoke(["sort"])
    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == [
        "ludeon.rimworld",
        "test.basemod",
        "test.depmod",
    ]


def test_sort_output_and_json(rimworld_env: Path) -> None:
    out_file = rimworld_env / "sorted.xml"
    result = _invoke(["sort", "--json", "--output", str(out_file)])
    assert result.exit_code == 0, result.output
    assert out_file.is_file()
    assert "test.depmod" in out_file.read_text(encoding="utf-8")
    assert '"changed": true' in result.output


def test_check_reports_missing_dependency(rimworld_env: Path) -> None:
    config = rimworld_env / "Config" / "ModsConfig.xml"
    make_mods_config(
        config,
        ["ludeon.rimworld", "test.depmod"],
    )
    result = _invoke(["check"])
    assert result.exit_code == 1
    assert "ERROR missing dependency: test.depmod -> test.basemod" in result.output


def test_check_clean(rimworld_env: Path) -> None:
    result = _invoke(["check"])
    assert result.exit_code == 0, result.output
    assert "No errors found." in result.output


def test_list_active_order(rimworld_env: Path) -> None:
    result = _invoke(["list"])
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert len(lines) == 3
    first = lines[0].split("\t")
    assert first[0] == "1"
    assert first[1] == "test.depmod"


def test_list_all(rimworld_env: Path) -> None:
    result = _invoke(["list", "--all"])
    assert result.exit_code == 0, result.output
    assert "active\tludeon.rimworld" in result.output
    assert "active\ttest.basemod" in result.output


def test_sort_save_writes_mods_config(rimworld_env: Path) -> None:
    result = _invoke(["sort", "--save"])
    assert result.exit_code == 0, result.output
    content = (rimworld_env / "Config" / "ModsConfig.xml").read_text(encoding="utf-8")
    assert content.index("ludeon.rimworld") < content.index("test.basemod")
    assert content.index("test.basemod") < content.index("test.depmod")


def test_sort_detects_circular_dependency(rimworld_env: Path) -> None:
    install = rimworld_env / "RimWorld"
    _write_mod(
        install / "Mods" / "CyclicA",
        "test.cyclica",
        "<loadAfter><li>test.cyclicb</li></loadAfter>",
    )
    _write_mod(
        install / "Mods" / "CyclicB",
        "test.cyclicb",
        "<loadAfter><li>test.cyclica</li></loadAfter>",
    )
    make_mods_config(
        rimworld_env / "Config" / "ModsConfig.xml",
        ["ludeon.rimworld", "test.cyclica", "test.cyclicb"],
    )
    result = _invoke(["sort"])
    assert result.exit_code == 1
    assert "circular dependency" in result.output
