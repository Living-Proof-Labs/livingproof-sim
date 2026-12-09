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

A simulator never imports `livingproof-robot`. This package registers `FakeSimulator` as `mock`.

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

## Stepping a simulator

`SteppableSimulator` is a `Simulator` that also has `step(command) -> SimulationObservation`.
It is optional: a simulator with only `setup`, `run` and `stop` is still a `Simulator`, loads
through `load_sim`, and `run(trial)` keeps its open-loop meaning. Check for stepping with
`isinstance(sim, SteppableSimulator)`.

The runner drives the loop. Each control tick it calls `sim.step(command)`, gives the
observation's `values` to the robot's controller, and sends the controller's actuator targets
with the next `step`. The simulator never sees the robot's code and the robot never sees the
simulator.

- One `step` call advances exactly one control period, `control_dt_s` from the setup config's
  `robot_model`.
- `command["actuator_targets"]` maps actuator name to a number. An empty or missing
  `actuator_targets` keeps the previous targets (initially the model's own nominal pose).
- `step` before `setup` or after `stop` raises `RuntimeError`.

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
(`livingproof-robot`); a simulator reads it as plain data and never imports the robot package.

| `robot_model` key | Meaning |
| --- | --- |
| `format` | Model file format, for example `"mjcf"`. |
| `path` | Path to the model file on this machine. |
| `sha256` | SHA-256 of that file. |
| `base_body` | Name of the robot's base body in the model. |
| `keyframe` | Optional name of a keyframe in the model. The simulator starts the robot from that keyframe's joint pose with the base at the world's start place. |
| `actuators` | Actuator names, in the order the controller writes them. |
| `sensors` | Names of model sensors to return each step. |
| `control_dt_s` | Control period in seconds; one `step` advances this much simulation time. |

### Step observation values

| `values` key | Returned by | Meaning |
| --- | --- | --- |
| `sensors` | every steppable simulator | Sensor name to a list of floats. |
| `joints` | every steppable simulator | Joint name to `{"position", "velocity"}`. |
| `base_pose` | every steppable simulator | `{"position": [x, y, z], "quaternion": [w, x, y, z]}` in the world's frame. |
| `contacts` | every steppable simulator | List of `{"geom_a", "geom_b", "depth"}`. |
| `actuator_targets` | the mock only | The last non-empty `actuator_targets` it received. |
| `robot_model` | the mock only | The `robot_model` mapping it was set up with, or `None`. |

The keys carry no scenario, route or grading terms.

## The mock simulator

`FakeSimulator` returns two observations by default. Step 0 has the values
`{"status": "ready", "simulator": "mock", "world": <the world passed to setup, or None>}`
and step 1 has `{"status": "done"}`. Observations passed to the constructor are returned
untouched.

`FakeSimulator` is a `SteppableSimulator`. Each `step` advances simulation time by
`robot_model.control_dt_s` (default `0.02`) and increments the step number from 1. Its
`values` have `sensors` (`[0.0]` for each sensor named in `robot_model`), `joints` (each
actuator named in `robot_model` at its last target, velocity `0.0`), a base pose at the origin,
no contacts, the last `actuator_targets` and the `robot_model` it was set up with, so a reader of
a run can see the model arrived. A non-empty `actuator_targets` replaces the previous targets.
It records every command in `step_commands`. `setup` resets the step number and targets, and
raises `ValueError` if `control_dt_s` is not a positive number.
