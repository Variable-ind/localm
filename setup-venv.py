#!/usr/bin/env python3
"""Configure a project-local persistent package target for pip and uv pip.

Run after the project's .venv has been created. Re-run after moving the project
so the generated configuration and activation scripts receive fresh paths.
"""
from pathlib import Path
import os
import re
import subprocess
import venv

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
PACKAGES = ROOT / ".site-packages"
CONFIG_DIR = ROOT / ".persistent-package-config"
PIP_CONFIG = CONFIG_DIR / "pip.conf"
UV_CONFIG = CONFIG_DIR / "uv.toml"
START = "# >>> PERSISTENT_PACKAGES >>>"
END = "# <<< PERSISTENT_PACKAGES <<<"


def remove_managed_blocks(content: str) -> str:
    return re.sub(re.escape(START) + r".*?" + re.escape(END), "", content, flags=re.S)


def get_venv_python() -> Path:
    if os.name == "nt":
        return VENV / "Scripts" / "python.exe"
    return VENV / "bin" / "python"


def get_site_packages(python: Path) -> Path:
    result = subprocess.check_output(
        [str(python), "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"],
        text=True,
    ).strip()
    return Path(result)


def configure_posix(scripts: Path, pip_config: Path, uv_config: Path) -> None:
    activate = scripts / "activate"
    if not activate.exists():
        raise RuntimeError(f"POSIX activation script not found: {activate}")

    pip_path = str(pip_config.resolve())
    uv_path = str(uv_config.resolve())

    activation = f'''\n{START}
if [ "${{_PERSISTENT_ACTIVE-}}" != "1" ]; then
    if [ "${{PIP_CONFIG_FILE+x}}" = "x" ]; then
        _PERSISTENT_HAD_PIP_CONFIG=1
        _PERSISTENT_OLD_PIP_CONFIG="$PIP_CONFIG_FILE"
    else
        _PERSISTENT_HAD_PIP_CONFIG=0
    fi
    if [ "${{UV_CONFIG_FILE+x}}" = "x" ]; then
        _PERSISTENT_HAD_UV_CONFIG=1
        _PERSISTENT_OLD_UV_CONFIG="$UV_CONFIG_FILE"
    else
        _PERSISTENT_HAD_UV_CONFIG=0
    fi
fi
_PERSISTENT_ACTIVE=1
export _PERSISTENT_ACTIVE
export PIP_CONFIG_FILE={pip_path!r}
export UV_CONFIG_FILE={uv_path!r}
{END}
'''

    deactivation = f'''\n{START}
if [ "${{1-}}" != "nondestructive" ]; then
    if [ "${{_PERSISTENT_HAD_PIP_CONFIG-0}}" = "1" ]; then
        export PIP_CONFIG_FILE="$_PERSISTENT_OLD_PIP_CONFIG"
    else
        unset PIP_CONFIG_FILE
    fi
    if [ "${{_PERSISTENT_HAD_UV_CONFIG-0}}" = "1" ]; then
        export UV_CONFIG_FILE="$_PERSISTENT_OLD_UV_CONFIG"
    else
        unset UV_CONFIG_FILE
    fi
    unset _PERSISTENT_ACTIVE _PERSISTENT_OLD_PIP_CONFIG _PERSISTENT_HAD_PIP_CONFIG
    unset _PERSISTENT_OLD_UV_CONFIG _PERSISTENT_HAD_UV_CONFIG
fi
{END}
'''

    content = remove_managed_blocks(activate.read_text(encoding="utf-8"))
    match = re.search(r"deactivate\s*\(\s*\)\s*\{", content)
    if not match:
        raise RuntimeError("Could not locate POSIX deactivate() in activate script")
    content = content[: match.end()] + "\n" + deactivation + content[match.end() :]
    activate.write_text(content.rstrip() + "\n\n" + activation, encoding="utf-8")


def configure_powershell(scripts: Path, pip_config: Path, uv_config: Path) -> None:
    activate = scripts / "Activate.ps1"
    if not activate.exists():
        raise RuntimeError(f"PowerShell activation script not found: {activate}")

    pip_path = str(pip_config.resolve()).replace("'", "''")
    uv_path = str(uv_config.resolve()).replace("'", "''")

    activation = f'''\n{START}
if ($env:_PERSISTENT_ACTIVE -ne '1') {{
    if (Test-Path Env:PIP_CONFIG_FILE) {{
        $env:_PERSISTENT_HAD_PIP_CONFIG = '1'
        $env:_PERSISTENT_OLD_PIP_CONFIG = $env:PIP_CONFIG_FILE
    }} else {{ $env:_PERSISTENT_HAD_PIP_CONFIG = '0' }}
    if (Test-Path Env:UV_CONFIG_FILE) {{
        $env:_PERSISTENT_HAD_UV_CONFIG = '1'
        $env:_PERSISTENT_OLD_UV_CONFIG = $env:UV_CONFIG_FILE
    }} else {{ $env:_PERSISTENT_HAD_UV_CONFIG = '0' }}
}}
$env:_PERSISTENT_ACTIVE = '1'
$env:PIP_CONFIG_FILE = '{pip_path}'
$env:UV_CONFIG_FILE = '{uv_path}'
{END}
'''

    deactivation = f'''\n{START}
if (-not $NonDestructive) {{
    if ($env:_PERSISTENT_HAD_PIP_CONFIG -eq '1') {{
        $env:PIP_CONFIG_FILE = $env:_PERSISTENT_OLD_PIP_CONFIG
    }} else {{ Remove-Item Env:PIP_CONFIG_FILE -ErrorAction SilentlyContinue }}
    if ($env:_PERSISTENT_HAD_UV_CONFIG -eq '1') {{
        $env:UV_CONFIG_FILE = $env:_PERSISTENT_OLD_UV_CONFIG
    }} else {{ Remove-Item Env:UV_CONFIG_FILE -ErrorAction SilentlyContinue }}
    Remove-Item Env:_PERSISTENT_ACTIVE, Env:_PERSISTENT_OLD_PIP_CONFIG, Env:_PERSISTENT_HAD_PIP_CONFIG, Env:_PERSISTENT_OLD_UV_CONFIG, Env:_PERSISTENT_HAD_UV_CONFIG -ErrorAction SilentlyContinue
}}
{END}
'''

    content = remove_managed_blocks(activate.read_text(encoding="utf-8"))
    match = re.search(r"function\s+global:deactivate[^\{]*\{", content, re.I)
    if not match:
        raise RuntimeError("Could not locate PowerShell deactivate function")
    content = content[: match.end()] + "\n" + deactivation + content[match.end() :]
    activate.write_text(content.rstrip() + "\n\n" + activation, encoding="utf-8")


def main() -> None:
    print("Configuring persistent packages for pip and uv pip...")
    PACKAGES.mkdir(parents=True, exist_ok=True)

    # Normally the GUI installer creates this first. Keep standalone use helpful.
    if not VENV.exists():
        print("Virtual environment not found; creating .venv...")
        venv.EnvBuilder(with_pip=True).create(VENV)

    python = get_venv_python()
    if not python.exists():
        raise RuntimeError(f"Virtual environment Python not found: {python}")

    site_packages = get_site_packages(python)
    site_packages.mkdir(parents=True, exist_ok=True)
    relative_path = os.path.relpath(PACKAGES, site_packages).replace(os.sep, "/")
    (site_packages / "persistent_packages.pth").write_text(relative_path + "\n", encoding="utf-8")

    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    target = PACKAGES.resolve().as_posix()
    PIP_CONFIG.write_text(f"[global]\ntarget = {target}\n", encoding="utf-8")
    # uv has its own config format; it does not read pip.conf or PIP_CONFIG_FILE.
    UV_CONFIG.write_text(f"[pip]\ntarget = {target!r}\n", encoding="utf-8")

    if os.name == "nt":
        configure_powershell(VENV / "Scripts", PIP_CONFIG, UV_CONFIG)
    else:
        configure_posix(VENV / "bin", PIP_CONFIG, UV_CONFIG)

    print("\nPersistent package setup complete.")
    print(f"  Project:       {ROOT}")
    print(f"  Environment:   {VENV}")
    print(f"  Packages:      {PACKAGES}")
    print(f"  pip config:    {PIP_CONFIG}")
    print(f"  uv config:     {UV_CONFIG}")
    print("\nActivate .venv, then use either 'pip install ...' or 'uv pip install ...'.")
    print("Re-run this script after moving the project or recreating .venv.")


if __name__ == "__main__":
    main()
