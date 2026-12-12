# SPDX-License-Identifier: Apache-2.0
import dataclasses
import subprocess
import sys
from importlib.metadata import entry_points, version
from pathlib import Path

import pytest

import livingproof_sim
from livingproof_sim import (
    FakeSimulator,
    SimInfo,
    SimResolutionError,
    Simulator,
    available_sims,
    describe_sim,
    load_sim,
)

# The required setup keys: trial and world, and robot (null for an open-loop run).
BASE = {"trial": "t1", "world": None, "robot": None}


FAKE = "livingproof_sim.contract:FakeSimulator"
OTHER = "other_provider.factory:build"


def write_dist(root: Path, dist_name: str, entry_points: str, dist_version: str = "1.0") -> None:
    root.mkdir(parents=True, exist_ok=True)
    folder = root / f"{dist_name.replace('-', '_')}-{dist_version}.dist-info"
    folder.mkdir()
    folder.joinpath("METADATA").write_text(
        f"Metadata-Version: 2.1\nName: {dist_name}\nVersion: {dist_version}\n",
        encoding="utf-8",
    )
    folder.joinpath("entry_points.txt").write_text(entry_points, encoding="utf-8")


def test_resolver_exports():
    assert livingproof_sim.load_sim is load_sim
    assert livingproof_sim.describe_sim is describe_sim
    assert livingproof_sim.available_sims is available_sims
    for name in ("load_sim", "describe_sim", "available_sims", "SimInfo", "SimResolutionError"):
        assert name in livingproof_sim.__all__
    assert issubclass(SimResolutionError, LookupError)


def test_mock_is_registered_in_the_sims_group():
    mocks = [ep for ep in entry_points(group="livingproof.sims") if ep.name == "mock"]
    assert len(mocks) == 1
    assert mocks[0].value == FAKE


def test_available_sims_includes_mock():
    assert "mock" in available_sims()


def test_available_sims_is_sorted_and_does_not_import_providers(monkeypatch, tmp_path):
    (tmp_path / "exploding_sim.py").write_text("raise RuntimeError('imported')\n", encoding="utf-8")
    write_dist(
        tmp_path,
        "sample-sims",
        "[livingproof.sims]\nzeta = exploding_sim:build\nalpha = exploding_sim:build\n",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    names = available_sims()
    assert names == sorted(names)
    assert {"alpha", "mock", "zeta"} <= set(names)
    assert "exploding_sim" not in sys.modules


def test_load_sim_returns_a_fresh_instance():
    first = load_sim("mock")
    second = load_sim("mock")
    assert isinstance(first, FakeSimulator)
    assert isinstance(first, Simulator)
    assert first is not second
    first.setup(BASE)
    assert first.setup_configs == [BASE]
    assert second.setup_configs == []


def test_unknown_sim_names_available_sims(monkeypatch, tmp_path):
    write_dist(
        tmp_path,
        "sample-sims",
        """\
[livingproof.sims]
mock = missing_mock:build
zeta = missing_zeta:build
alpha = missing_alpha:build
Bad = missing_bad:build
""",
    )
    monkeypatch.setattr(sys, "path", [str(tmp_path)])
    with pytest.raises(SimResolutionError) as exc:
        load_sim("nope")
    message = str(exc.value)
    assert isinstance(exc.value, LookupError)
    assert "nope" in message
    assert "alpha, mock, zeta" in message
    assert "Bad" not in message
    with pytest.raises(SimResolutionError, match="alpha, mock, zeta"):
        describe_sim("nope")


def test_unknown_sim_reports_none_installed(monkeypatch, tmp_path):
    write_dist(tmp_path, "empty-dist", "")
    monkeypatch.setattr(sys, "path", [str(tmp_path)])
    for resolve in (load_sim, describe_sim):
        with pytest.raises(SimResolutionError) as exc:
            resolve("nope")
        message = str(exc.value)
        assert "nope" in message
        assert "none installed" in message


@pytest.mark.parametrize("name", ["Mock", "bad_name", "9sim", "-no"])
@pytest.mark.parametrize("resolve", [load_sim, describe_sim])
def test_invalid_sim_name(resolve, name):
    with pytest.raises(SimResolutionError) as exc:
        resolve(name)
    message = str(exc.value)
    assert "Invalid simulator name" in message
    assert name in message


@pytest.mark.parametrize(
    ("sim_name", "value_a", "value_b"),
    [
        ("mock", FAKE, OTHER),
        ("mock", FAKE, FAKE),
        ("walker", FAKE, OTHER),
        ("walker", FAKE, FAKE),
    ],
)
@pytest.mark.parametrize("resolve", [load_sim, describe_sim])
def test_duplicate_providers_fail(monkeypatch, tmp_path, resolve, sim_name, value_a, value_b):
    path_a = tmp_path / "a"
    path_b = tmp_path / "b"
    write_dist(path_a, "provider-a", f"[livingproof.sims]\n{sim_name} = {value_a}\n")
    write_dist(path_b, "provider-b", f"[livingproof.sims]\n{sim_name} = {value_b}\n")
    for ordered in ((path_a, path_b), (path_b, path_a)):
        monkeypatch.setattr(sys, "path", [str(path) for path in ordered])
        with pytest.raises(SimResolutionError) as exc:
            resolve(sim_name)
        message = str(exc.value)
        assert sim_name in message
        assert "provider-a" in message
        assert "provider-b" in message
        assert value_a in message
        assert value_b in message


def test_load_failure_is_wrapped(monkeypatch, tmp_path):
    write_dist(
        tmp_path,
        "broken-provider",
        "[livingproof.sims]\nghost = missing_sim_provider:build\n",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    with pytest.raises(SimResolutionError) as exc:
        load_sim("ghost")
    message = str(exc.value)
    assert "ghost" in message
    assert "ModuleNotFoundError" in message


def test_factory_failure_is_wrapped(monkeypatch, tmp_path):
    (tmp_path / "failing_factory.py").write_text(
        "def build():\n    raise ValueError('no engine')\n", encoding="utf-8"
    )
    write_dist(
        tmp_path,
        "failing-factory",
        "[livingproof.sims]\nfailing = failing_factory:build\n",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    with pytest.raises(SimResolutionError) as exc:
        load_sim("failing")
    message = str(exc.value)
    assert "failing" in message
    assert "ValueError" in message
    assert "no engine" in message


def test_provider_result_must_be_a_simulator(monkeypatch, tmp_path):
    (tmp_path / "plain_provider.py").write_text(
        "def build():\n    return {'running': True}\n",
        encoding="utf-8",
    )
    write_dist(
        tmp_path,
        "plain-provider",
        "[livingproof.sims]\nplain = plain_provider:build\n",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    with pytest.raises(SimResolutionError) as exc:
        load_sim("plain")
    message = str(exc.value)
    assert "plain" in message
    assert "did not return a Simulator" in message


def test_provider_must_be_callable(monkeypatch, tmp_path):
    (tmp_path / "stone_provider.py").write_text("VALUE = 1\n", encoding="utf-8")
    write_dist(
        tmp_path,
        "stone-provider",
        "[livingproof.sims]\nstone = stone_provider:VALUE\n",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    with pytest.raises(SimResolutionError) as exc:
        load_sim("stone")
    message = str(exc.value)
    assert "stone" in message
    assert "not callable" in message


def test_describe_sim_mock():
    info = describe_sim("mock")
    assert info == SimInfo(
        name="mock",
        distribution="livingproof-sim",
        version=version("livingproof-sim"),
        entry_point="livingproof_sim.contract:FakeSimulator",
    )
    assert info.version
    assert dataclasses.is_dataclass(info)
    with pytest.raises(dataclasses.FrozenInstanceError):
        info.name = "other"  # type: ignore[misc]


def test_describe_sim_reads_metadata_without_importing_the_provider(monkeypatch, tmp_path):
    (tmp_path / "exploding_provider.py").write_text(
        "raise RuntimeError('provider imported')\n", encoding="utf-8"
    )
    write_dist(
        tmp_path,
        "exploding-provider",
        "[livingproof.sims]\nboom = exploding_provider:build\n",
        dist_version="2.3.4",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    info = describe_sim("boom")
    assert info == SimInfo(
        name="boom",
        distribution="exploding-provider",
        version="2.3.4",
        entry_point="exploding_provider:build",
    )
    assert "exploding_provider" not in sys.modules
    with pytest.raises(SimResolutionError, match="provider imported"):
        load_sim("boom")


def test_registry_import_does_not_load_click():
    script = (
        "import sys\n"
        "import livingproof_sim.registry\n"
        "assert 'click' not in sys.modules\n"
        "assert 'livingproof_sim.cli' not in sys.modules\n"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-c", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_mock_lifecycle_through_the_registry():
    sim = load_sim("mock")
    sim.setup({"trial": "t1", "world": {"id": "hallway", "version": "1"}, "robot": None})
    observations = sim.run({"name": "t1"})
    sim.stop()
    assert [obs.step for obs in observations] == [0, 1]
    assert observations[0].values == {
        "status": "ready",
        "simulator": "mock",
        "world": {"id": "hallway", "version": "1"},
    }
    assert observations[1].values == {"status": "done"}
    assert isinstance(sim, FakeSimulator)
    assert sim.run_trials == [{"name": "t1"}]
    assert sim.stopped is True
    with pytest.raises(RuntimeError, match="setup\\(\\) must be called"):
        sim.run({"name": "t1"})


def test_available_sims_silently_skips_invalid_names(monkeypatch, tmp_path):
    write_dist(
        tmp_path,
        "badly-named",
        "[livingproof.sims]\nBad = bad_provider:build\nbad_name = bad_provider:build\n"
        "9sim = bad_provider:build\ngood = bad_provider:build\n",
    )
    monkeypatch.setattr(sys, "path", [str(tmp_path)])
    assert available_sims() == ["good"]
    with pytest.raises(SimResolutionError, match="Available simulators: good."):
        load_sim("nope")


def test_invalid_name_skipping_is_documented():
    root = Path(__file__).resolve().parents[1]
    sources = {
        "registry docstring": livingproof_sim.registry.__doc__ or "",
        "available_sims docstring": available_sims.__doc__ or "",
        "README.md": (root / "README.md").read_text(encoding="utf-8"),
        "docs/simulators.md": (root / "docs/simulators.md").read_text(encoding="utf-8"),
    }
    for where, text in sources.items():
        flat = " ".join(text.split())
        assert "silently skipped" in flat, f"{where} does not say invalid names are skipped"


PROVIDERS = {
    "import": "{exc}\n",
    "attribute": "def __getattr__(name):\n    {exc}\n",
    "call": "def build():\n    {exc}\n",
}


def install_raising_provider(monkeypatch, tmp_path, stage, exc_source):
    module = f"raising_{stage}_provider"
    body = PROVIDERS[stage].format(exc=f"raise {exc_source}")
    (tmp_path / f"{module}.py").write_text(body, encoding="utf-8")
    write_dist(tmp_path, f"raising-{stage}", f"[livingproof.sims]\nraiser = {module}:build\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.delitem(sys.modules, module, raising=False)


@pytest.mark.parametrize("stage", ["import", "attribute", "call"])
@pytest.mark.parametrize(
    ("exc_source", "exc_type", "text"),
    [
        ("SystemExit(3)", SystemExit, "SystemExit: 3"),
        ("GeneratorExit('closing')", GeneratorExit, "GeneratorExit: closing"),
        ("ValueError('no engine')", ValueError, "ValueError: no engine"),
    ],
)
def test_provider_base_exceptions_are_wrapped(
    monkeypatch, tmp_path, stage, exc_source, exc_type, text
):
    install_raising_provider(monkeypatch, tmp_path, stage, exc_source)
    with pytest.raises(SimResolutionError) as exc:
        load_sim("raiser")
    message = str(exc.value)
    assert "raiser" in message
    assert text in message
    assert isinstance(exc.value.__cause__, exc_type)


@pytest.mark.parametrize("stage", ["import", "attribute", "call"])
def test_keyboard_interrupt_propagates(monkeypatch, tmp_path, stage):
    install_raising_provider(monkeypatch, tmp_path, stage, "KeyboardInterrupt")
    with pytest.raises(KeyboardInterrupt):
        load_sim("raiser")
