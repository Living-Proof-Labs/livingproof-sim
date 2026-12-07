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
