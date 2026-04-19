"""Server configuration and LTspice installation discovery."""

from __future__ import annotations

import os
import platform
import plistlib
from dataclasses import dataclass
from pathlib import Path

from .io_utils import ensure_dir, truthy_env
from .models import InstallationStatus


@dataclass(slots=True)
class AppConfig:
    platform_name: str
    ltspice_bin: Path | None
    ltspice_app: Path | None
    work_root: Path
    state_root: Path
    gui_enabled: bool
    plot_dpi: int
    allowed_roots: tuple[Path, ...]
    pyobjc_available: bool

    @property
    def gui_supported(self) -> bool:
        return self.platform_name == "darwin" and self.ltspice_app is not None


def _default_app_paths() -> tuple[Path | None, Path | None]:
    if platform.system().lower() == "darwin":
        app = Path("/Applications/LTspice.app")
        binary = app / "Contents" / "MacOS" / "LTspice"
        return (binary if binary.exists() else None, app if app.exists() else None)
    return (None, None)


def _parse_allowed_roots(work_root: Path) -> tuple[Path, ...]:
    raw = os.getenv("LTSPICE_MCP_ALLOWED_ROOTS")
    if raw:
        roots = [Path(part).expanduser().resolve() for part in raw.split(":") if part.strip()]
    else:
        home = Path.home()
        candidates = [
            home / "Desktop",
            home / "Documents",
            home / "Downloads",
            work_root,
        ]
        roots = [path.resolve() for path in candidates if path.exists()]
    unique: list[Path] = []
    for root in roots:
        if root not in unique:
            unique.append(root)
    return tuple(unique)


def _detect_pyobjc() -> bool:
    try:
        import Quartz  # noqa: F401

        return True
    except Exception:
        return False


def load_config() -> AppConfig:
    default_bin, default_app = _default_app_paths()
    raw_bin = os.getenv("LTSPICE_BIN")
    raw_app = os.getenv("LTSPICE_APP")
    ltspice_bin = Path(raw_bin).expanduser() if raw_bin else default_bin
    ltspice_app = Path(raw_app).expanduser() if raw_app else default_app

    work_root = ensure_dir(
        Path(
            os.getenv(
                "LTSPICE_MCP_WORK_ROOT",
                str(Path.home() / "Library" / "Caches" / "ltspice-mcp" / "workspaces"),
            )
        ).expanduser()
    )
    state_root = ensure_dir(Path.home() / ".cache" / "ltspice-mcp")
    gui_enabled = truthy_env("LTSPICE_MCP_ENABLE_GUI", default=False)
    plot_dpi = int(os.getenv("LTSPICE_MCP_PLOT_DPI", "150"))

    return AppConfig(
        platform_name=platform.system().lower(),
        ltspice_bin=ltspice_bin,
        ltspice_app=ltspice_app,
        work_root=work_root,
        state_root=state_root,
        gui_enabled=gui_enabled,
        plot_dpi=plot_dpi,
        allowed_roots=_parse_allowed_roots(work_root),
        pyobjc_available=_detect_pyobjc(),
    )


def _read_ltspice_version(config: AppConfig) -> str | None:
    if config.platform_name == "darwin" and config.ltspice_app:
        info_path = config.ltspice_app / "Contents" / "Info.plist"
        if info_path.exists():
            with info_path.open("rb") as handle:
                info = plistlib.load(handle)
            return info.get("CFBundleShortVersionString") or info.get("CFBundleVersion")
    return None


def installation_status(
    config: AppConfig, *, accessibility_granted: bool = False
) -> InstallationStatus:
    notes: list[str] = []
    if config.platform_name == "darwin":
        notes.append("macOS backend supports batch simulation and best-effort GUI automation.")
    else:
        notes.append("Non-macOS backends support the simulation core only in this version.")
    if config.ltspice_bin and not config.ltspice_bin.exists():
        notes.append("Configured LTSPICE_BIN does not exist.")
    return InstallationStatus(
        platform=config.platform_name,
        ltspice_bin=str(config.ltspice_bin) if config.ltspice_bin else None,
        ltspice_app=str(config.ltspice_app) if config.ltspice_app else None,
        installed=bool(config.ltspice_bin and config.ltspice_bin.exists()),
        version=_read_ltspice_version(config),
        gui_enabled=config.gui_enabled,
        gui_supported=config.gui_supported,
        pyobjc_available=config.pyobjc_available,
        accessibility_granted=accessibility_granted,
        notes=notes,
    )
