import sys
from pathlib import Path

from dwarf_alpaca import runtime_paths


def test_source_run_uses_working_folder(monkeypatch, tmp_path):
    monkeypatch.delenv(runtime_paths.DATA_DIR_ENV, raising=False)
    monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.chdir(tmp_path)

    assert runtime_paths.app_data_directory() == Path.cwd()


def test_frozen_windows_keeps_data_beside_executable(monkeypatch, tmp_path):
    monkeypatch.delenv(runtime_paths.DATA_DIR_ENV, raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "executable", str(tmp_path / "DwarfAlpacaGUI.exe"))

    assert runtime_paths.app_data_directory() == tmp_path.resolve()


def test_frozen_macos_uses_application_support(monkeypatch, tmp_path):
    monkeypatch.delenv(runtime_paths.DATA_DIR_ENV, raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    bundle = tmp_path / "Applications" / "dwarfAlp.app" / "Contents" / "MacOS"
    monkeypatch.setattr(sys, "executable", str(bundle / "DwarfAlpacaGUI"))

    expected = tmp_path / "Library" / "Application Support" / "dwarfAlp"
    assert runtime_paths.app_data_directory() == expected
    # Nothing is written inside the signed, possibly read-only bundle.
    assert bundle not in runtime_paths.app_data_directory().parents

    assert runtime_paths.ensure_app_data_directory() == expected
    assert expected.is_dir()


def test_data_directory_override(monkeypatch, tmp_path):
    monkeypatch.setenv(runtime_paths.DATA_DIR_ENV, str(tmp_path / "custom"))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "platform", "darwin")

    assert runtime_paths.app_data_directory() == (tmp_path / "custom").resolve()


def test_resource_path_prefers_pyinstaller_bundle(monkeypatch, tmp_path):
    (tmp_path / "images").mkdir()
    (tmp_path / "images" / "splash.png").write_bytes(b"png")
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)

    assert runtime_paths.resource_path("images", "splash.png") == (
        tmp_path / "images" / "splash.png"
    )


def test_resource_path_finds_source_images(monkeypatch):
    monkeypatch.delattr(sys, "_MEIPASS", raising=False)
    monkeypatch.delattr(sys, "frozen", raising=False)

    assert runtime_paths.resource_path("images", "dwarfalplogo.png").is_file()
