# SPDX-License-Identifier: Apache-2.0
import json
import sys

from click.testing import CliRunner

from livingproof_sim.cli import sim


def test_help_and_probe_fake():
    runner = CliRunner()
    help_res = runner.invoke(sim, ["--help"])
    assert help_res.exit_code == 0
    assert "probe-fake" in help_res.output
    assert "list" in help_res.output

    probe_res = runner.invoke(sim, ["probe-fake"])
    assert probe_res.exit_code == 0, probe_res.output
    data = json.loads(probe_res.output)
    assert len(data) == 2
    assert data[0]["step"] == 0


def test_list_prints_installed_simulators_one_per_line():
    res = CliRunner().invoke(sim, ["list"])
    assert res.exit_code == 0, res.output
    assert "mock" in res.output.splitlines()


def test_list_reports_none_installed(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "path", [str(tmp_path)])
    res = CliRunner().invoke(sim, ["list"])
    assert res.exit_code == 0, res.output
    assert res.output == "none installed\n"
