# SPDX-License-Identifier: Apache-2.0
import os
import subprocess
import sys
from importlib.metadata import entry_points
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_entry_point_registered():
    eps = [ep for ep in entry_points(group="livingproof.commands") if ep.name == "sim"]
    assert len(eps) == 1
    assert eps[0].value == "livingproof_sim.cli:sim"


def test_clean_wheel_install(tmp_path):
    dist_dir = tmp_path / "dist"
    subprocess.run(
        [sys.executable, "-m", "build", "--wheel", "--no-isolation", "--outdir", str(dist_dir)],
        cwd=ROOT,
        check=True,
    )
    (wheel,) = dist_dir.glob("livingproof_sim-*.whl")

    venv_dir = tmp_path / "venv"
    subprocess.run(["uv", "venv", "--python", sys.executable, str(venv_dir)], check=True)
    bin_dir = venv_dir / ("Scripts" if os.name == "nt" else "bin")
    python = bin_dir / "python"
    cli_bin = bin_dir / "livingproof-sim"

    subprocess.run(
        ["uv", "pip", "install", "--python", str(python), "--no-cache", str(wheel)],
        check=True,
    )

    res = subprocess.run([str(cli_bin), "probe-fake"], capture_output=True, text=True, check=True)
    assert '"step": 0' in res.stdout

    probe = (
        "from importlib.metadata import entry_points; "
        "entries = entry_points(group='livingproof.commands', name='sim'); "
        "assert len(entries) == 1, entries; "
        "next(iter(entries)).load().main(['probe-fake'], standalone_mode=False)"
    )
    plugin = subprocess.run(
        [str(python), "-I", "-c", probe], capture_output=True, text=True, check=False
    )
    assert plugin.returncode == 0, plugin.stderr
    assert plugin.stdout == res.stdout
