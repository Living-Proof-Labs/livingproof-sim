# SPDX-License-Identifier: Apache-2.0
import pytest

from livingproof_sim import FakeSimulator, SimulationObservation, Simulator


def test_fake_simulator_satisfies_protocol():
    fake = FakeSimulator()
    assert isinstance(fake, Simulator)


def test_fake_simulator_lifecycle_and_determinism():
    expected = [SimulationObservation(step=0, time_s=0.1, values={"x": 1.0})]
    fake = FakeSimulator(observations=expected)
    with pytest.raises(RuntimeError, match="setup\\(\\) must be called"):
        fake.run({"trial": "t1"})

    fake.setup({"world": "hallway"})
    obs = fake.run({"trial": "t1"})
    fake.stop()

    assert obs == expected
    assert fake.setup_configs == [{"world": "hallway"}]
    assert fake.run_trials == [{"trial": "t1"}]
    assert fake.stopped is True


def test_default_observations_echo_the_setup_world():
    fake = FakeSimulator()
    world = {"id": "hallway", "version": "1"}
    fake.setup({"trial": "t1", "world": world})
    first, second = fake.run({"name": "t1"})
    assert (first.step, first.time_s) == (0, 0.0)
    assert first.values == {"status": "ready", "simulator": "mock", "world": world}
    assert (second.step, second.time_s) == (1, 0.02)
    assert second.values == {"status": "done"}
    assert fake.setup_configs == [{"trial": "t1", "world": world}]


def test_default_observations_report_no_world_when_none_is_given():
    fake = FakeSimulator()
    fake.setup({"backend": "fake"})
    first, _ = fake.run({"name": "t1"})
    assert first.values == {"status": "ready", "simulator": "mock", "world": None}


def test_world_follows_the_latest_setup():
    fake = FakeSimulator()
    fake.setup({"world": "one"})
    assert fake.run({})[0].values["world"] == "one"
    fake.stop()
    fake.setup({"world": "two"})
    assert fake.run({})[0].values["world"] == "two"
    fake.stop()
    fake.setup({})
    assert fake.run({})[0].values["world"] is None


def test_custom_observations_are_returned_untouched():
    custom = [SimulationObservation(step=7, time_s=1.5, values={"x": 1})]
    fake = FakeSimulator(observations=custom)
    fake.setup({"world": "hallway"})
    assert fake.run({}) == custom
