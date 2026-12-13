# Living Proof Sim

Python interfaces and deterministic test doubles for simulation backends. The contract covers setting up, running, and stopping a trial and returning its observations. It does not define robot behavior or grade a trial.

[Verifier](https://github.com/Living-Proof-Labs/livingproof-verifier) can use this contract without launching a physics engine. [MuJoCo](https://github.com/Living-Proof-Labs/livingproof-sim-mujoco) and [Gazebo](https://github.com/Living-Proof-Labs/livingproof-sim-gazebo) are implementation targets. Robot inputs and capabilities belong in the [robot contract](https://github.com/Living-Proof-Labs/livingproof-robot).

The package includes `Simulator`, an in-memory `FakeSimulator`, and a registry that lets a runner find a simulator by name. Once installed with Living Proof, run `livingproof sim probe-fake` to see sample observations without a physics engine, or `livingproof sim list` to see the installed simulators.

## Finding a simulator

Simulator packages register a zero-argument callable that returns a `Simulator` under the `livingproof.sims` entry-point group. Names match `[a-z][a-z0-9-]*`. An entry point whose name does not match is silently skipped: `available_sims()` and `livingproof sim list` do not show it, and `load_sim` and `describe_sim` cannot select it. If a simulator you installed is missing from the list, check its entry-point name. This package registers `FakeSimulator` as `mock`.

```toml
[project.entry-points."livingproof.sims"]
my-sim = "my_package.sim:MySimulator"
```

```python
from livingproof_sim import available_sims, describe_sim, load_sim

available_sims()  # ["mock", ...], sorted, without importing providers
sim = load_sim("mock")  # a new Simulator each call
describe_sim("mock")  # SimInfo(name, distribution, version, entry_point), no provider import
```

`load_sim` and `describe_sim` raise `SimResolutionError` (a `LookupError`) for an invalid or unknown name, for two distributions providing the same name, and, for `load_sim`, for a provider that fails to load or when called, is not callable or does not return a `Simulator`. A provider that raises `SystemExit` or another `BaseException` while being imported, loaded or called is wrapped the same way; only `KeyboardInterrupt` propagates unchanged. A runner records which simulator ran from `describe_sim`, so it never reads package metadata itself.

With its default observations, `FakeSimulator.run` reports the `world` value passed to `setup` (or `None`) in step 0, so a reader of a run can see which world the runner asked for.

## Driving a simulator with a robot

The simulator closes the control loop. `ControlledSimulator` is an optional extension: a `Simulator` that also has `run_with_robot(trial, robot)`, which calls `robot.control(sensors, command)` once every control period (`control_dt_s`) and applies the returned actuator targets to the next period. A simulator with only `setup`, `run` and `stop` is still a valid `Simulator`, and `run(trial)` needs no robot. The `robot` is any object with `model()` and `control(sensors, command)`, the `ControllableRobot` contract of [livingproof-robot](https://github.com/Living-Proof-Labs/livingproof-robot); this package describes it with the local structural protocol `RobotController`, so the dependency runs one way and the robot never knows about a simulator. The setup config may carry an optional `robot_model` mapping (`format`, `path`, `sha256`, `base_body`, `keyframe`, `actuators`, `sensors`, `control_dt_s`) that tells the simulator which model to spawn; it is checked against livingproof-robot's robot model schema. `FakeSimulator` implements `run_with_robot` and records each `control` call. See [docs/simulators.md](docs/simulators.md) for the setup keys and the observation's `values` keys.

```python
from livingproof_robot import FakeRobot
from livingproof_sim import ControlledSimulator, load_sim

robot = FakeRobot()
sim = load_sim("mock")
sim.setup(
    {
        "trial": "walk",  # trial, world and robot are required; world and robot may be None
        "world": {"id": "hallway-open", "version": "0.1.0"},
        "robot": "my-robot",
        "robot_model": robot.model().to_config(),  # checked against livingproof-robot's model schema
    }
)
if isinstance(sim, ControlledSimulator):
    observations = sim.run_with_robot({"steps": 3}, robot)  # control() at 0.0, 0.02, 0.04 s
sim.stop()
```

## Ending a trial early

Only the runner (the verifier) may end a closed-loop trial before its planned control periods run out: the robot crossed a boundary of the world, or the trial's outcome is already settled. The simulator never ends a trial on its own. The runner raises `EndTrial(EndRequest(reason, tick))` from `robot.control()`. A `ControlledSimulator` then makes no further `control` calls, finishes its media and **returns** the observations recorded so far: step 0 up to the one that ending call received. A real simulator that writes trial media, such as sim-mujoco, lists it as `media` on the last of those, as for a full trial; `FakeSimulator` writes its media file but adds no `media` entries. So the recording up to the end is always kept. `reason` is a slug such as `mission-done` or `left-world`, and the runner owns its vocabulary. The first end is final: the runner keeps that first `EndRequest`, and if the simulator calls `control` again it counts the call and raises `EndTrial` with the first request again. `classify_run(planned_steps=..., control_calls=..., ended=..., raised=..., observations=...)` returns a `RunResult` whose `outcome` is `completed`, `ended-early` or `execution-error`, and `to_record()` gives the result and the end to record with the run. The runner checks the simulator's side too: an end that propagates, extra `control` calls, or the wrong number of returned observations is an `execution-error`. See [docs/simulators.md](docs/simulators.md#ending-a-trial-early) for the rules.
