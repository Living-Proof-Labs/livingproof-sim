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


def test_sims_entry_point_registered():
    eps = [ep for ep in entry_points(group="livingproof.sims") if ep.name == "mock"]
    assert len(eps) == 1
    assert eps[0].value == "livingproof_sim.contract:FakeSimulator"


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

    listed = subprocess.run([str(cli_bin), "list"], capture_output=True, text=True, check=True)
    assert listed.stdout.splitlines() == ["mock"]

    sims = (
        "from importlib.metadata import entry_points; "
        "entries = entry_points(group='livingproof.sims'); "
        "assert [(e.name, e.value) for e in entries] == "
        "[('mock', 'livingproof_sim.contract:FakeSimulator')], list(entries); "
        "from livingproof_sim import describe_sim, load_sim; "
        "info = describe_sim('mock'); "
        "assert info.distribution == 'livingproof-sim' and info.version, info; "
        "w = {'id': 'w', 'version': '1'}; "
        "sim = load_sim('mock'); sim.setup({'trial': 't', 'world': w, 'robot': None}); "
        "assert sim.run({})[0].values['world'] == w; sim.stop(); "
        "from livingproof_sim import validate_setup, validate_trial, validate_values; "
        "validate_setup({'trial': 't', 'world': None, 'robot': None, 'media_dir': '/tmp'}); validate_trial({'name': 't'}); "
        "validate_values({'contacts': []})\n"
        "from livingproof_sim import ContractValidationError\n"
        "try:\n    validate_setup({'trial': 't', 'world': None, 'robot': None, 'medias_dir': '/tmp'})\n"
        "except ContractValidationError as error:\n    assert error.key == 'medias_dir', error\n"
        "else:\n    raise AssertionError('unknown key accepted')"
    )
    resolved = subprocess.run(
        [str(python), "-I", "-c", sims], capture_output=True, text=True, check=False
    )
    assert resolved.returncode == 0, resolved.stderr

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

    plugin_list = (
        "from importlib.metadata import entry_points; "
        "next(iter(entry_points(group='livingproof.commands', name='sim')))"
        ".load().main(['list'], standalone_mode=False)"
    )
    plugin_listed = subprocess.run(
        [str(python), "-I", "-c", plugin_list], capture_output=True, text=True, check=False
    )
    assert plugin_listed.returncode == 0, plugin_listed.stderr
    assert plugin_listed.stdout.splitlines() == ["mock"]
