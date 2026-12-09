# Simulators

A runner finds a simulator by name, the way it finds a robot, and never imports a concrete
simulator. Providers register under the `livingproof.sims` entry-point group.

## Register a simulator

A simulator package registers a zero-argument callable that returns a `Simulator`
(`setup(config)`, `run(trial)` and `stop()`). Names match `[a-z][a-z0-9-]*`.
An entry point whose name does not match is silently skipped: `available_sims()` and
`livingproof sim list` do not show it, and `load_sim` and `describe_sim` cannot select it.
If a simulator you installed is missing from the list, check its entry-point name.

```toml
[project.entry-points."livingproof.sims"]
my-sim = "my_package.sim:MySimulator"
```

A simulator does not need `livingproof-robot` to be installed; see "Driving a simulator with a robot". This package registers `FakeSimulator` as `mock`.

## Find and describe a simulator

| Call | Result |
| --- | --- |
| `available_sims()` | Sorted installed names, without importing providers. |
| `load_sim(name)` | A new `Simulator` for `name`. |
| `describe_sim(name)` | A frozen `SimInfo` with `name`, `distribution`, `version` and `entry_point`, read from distribution metadata without importing the provider. |

`load_sim` and `describe_sim` raise `SimResolutionError`, a `LookupError`, when the name is
invalid or unknown (the message lists the available simulators, or `none installed`), when two
distributions provide the same name (the message names both), and, for `load_sim`, when the
provider fails to load or when called, is not callable, or returns something that is not a
`Simulator`. A provider that raises `SystemExit` or another `BaseException` while being imported,
loaded or called is wrapped the same way, chained to the original; only `KeyboardInterrupt`
propagates unchanged.

`livingproof sim list` prints the installed simulator names, one per line.

## Driving a simulator with a robot

The simulator closes the control loop, not the runner. `ControlledSimulator` is a `Simulator`
that also has `run_with_robot(trial, robot) -> list[SimulationObservation]`. It is optional: a
simulator with only `setup`, `run` and `stop` is still a `Simulator`, loads through `load_sim`,
and `run(trial)` keeps its open-loop meaning and needs no robot. Check for the loop with
`isinstance(sim, ControlledSimulator)`.

The runner loads the robot, hands it to the simulator and reads the observations back. During
`run_with_robot` the simulator calls `robot.control(sensors, command)` once per control period
(`control_dt_s`), in order, and applies the returned actuator targets to the next period.

- `robot` is any object with `model()` and `control(sensors, command)`. This is the
  `ControllableRobot` contract of `livingproof-robot`. This package describes it with the local
  structural protocol `RobotController` rather than importing `livingproof-robot`, so the
  dependency runs one way: a simulator knows the robot contract, and a robot never knows about a
  simulator.
- `sensors` is the latest observation's `values` (see below). `command` is the trial's
  `command` mapping, empty if absent.
- `control` returns a mapping from actuator name to a number. An empty mapping keeps the
  previous targets (initially none, which the model reads as its own nominal pose).
- The trial may set `steps`, the number of control periods to run.
- `run_with_robot` before `setup` or after `stop` raises `RuntimeError`.

### Setup config

`setup(config)` receives a mapping. The contract only documents and passes these keys; it opens
no file.

| Key | Meaning |
| --- | --- |
| `trial` | The trial being run. |
| `world` | The world to set up. |
| `robot` | The robot's name. |
| `robot_model` | Optional. The model the simulator should spawn, a mapping with the keys below. |

`robot_model` has the same keys as `RobotModel.to_config()` in the robot contract
(`livingproof-robot`); a simulator reads it as plain data. When the setup config has no `robot_model`, `run_with_robot` uses the robot's own `model().to_config()`.

| `robot_model` key | Meaning |
| --- | --- |
| `format` | Model file format, for example `"mjcf"`. |
| `path` | Path to the model file on this machine. |
| `sha256` | SHA-256 of that file. |
| `base_body` | Name of the robot's base body in the model. |
| `keyframe` | Optional name of a keyframe in the model. The simulator starts the robot from that keyframe's joint pose with the base at the world's start place. |
| `actuators` | Actuator names, in the order the controller writes them. |
| `sensors` | Names of model sensors to return each control period. |
| `control_dt_s` | Control period in seconds; the run loop calls `control` once per period. |

### Observation values in a robot loop

| `values` key | Returned by | Meaning |
| --- | --- | --- |
| `sensors` | every controlled simulator | Sensor name to a list of floats. |
| `joints` | every controlled simulator | Joint name to `{"position", "velocity"}`. |
| `base_pose` | every controlled simulator | `{"position": [x, y, z], "quaternion": [w, x, y, z]}` in the world's frame. |
| `contacts` | every controlled simulator | List of `{"geom_a", "geom_b", "depth"}`. |
| `actuator_targets` | the mock only | The last non-empty `actuator_targets` it received. |
| `robot_model` | the mock only | The `robot_model` in use: the setup config's, else the robot's own. |

The keys carry no scenario, route or grading terms.

## The mock simulator

`FakeSimulator` returns two observations by default. Step 0 has the values
`{"status": "ready", "simulator": "mock", "world": <the world passed to setup, or None>}`
and step 1 has `{"status": "done"}`. Observations passed to the constructor are returned
untouched.

`FakeSimulator` is a `ControlledSimulator`. `run_with_robot` returns the initial observation
(step 0, time 0) followed by one observation per control period (step `n`, time `n *
control_dt_s`), `steps` periods in all (default 3). Before each period it calls
`robot.control(sensors, command)` once, passing the previous observation's `values`, and records
the call in `control_calls` as `{"tick", "time_s", "sensors", "command"}`, so a reader can check
the order and timing. Its `values` have `sensors` (`[0.0]` for each sensor in the model), `joints`
(each actuator at its last target, velocity `0.0`), a base pose at the origin, no contacts, the
last `actuator_targets` and the `robot_model` in use, so a reader of a run can see the model
arrived. `control_dt_s` comes from the setup config's `robot_model`, else the robot's own model,
else `0.02`. `setup` raises `ValueError` if `control_dt_s` is not a positive number and
`TypeError` if `robot_model` is not a mapping; `run_with_robot` raises `TypeError` for a robot
without `model` and `control` or for non-numeric targets.
