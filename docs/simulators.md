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

livingproof-sim depends on `livingproof-robot` for the robot model schema that the setup config's `robot_model` is checked against; the dependency runs one way, and a robot never depends on a simulator. This package registers `FakeSimulator` as `mock`.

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
- `control` returns a mapping from actuator name to a number. A simulator checks it with
  `validate_targets(targets, robot_model)` (see "Checking control targets") before it applies it. An empty mapping keeps the
  previous targets (initially none, which the model reads as its own nominal pose).
- The trial may set `steps`, the number of control periods to run.
- `run_with_robot` before `setup` or after `stop` raises `RuntimeError`.

### Schemas: the source of truth

The keys below are defined by JSON Schemas (draft 2020-12) shipped in the package, and the
schemas, not these tables, are the source of truth:

| Schema | Checks | Validate with |
| --- | --- | --- |
| [`setup.schema.json`](https://github.com/Living-Proof-Labs/livingproof-sim/blob/main/src/livingproof_sim/schemas/setup.schema.json) | the `setup(config)` mapping | `validate_setup(config)` |
| [`trial.schema.json`](https://github.com/Living-Proof-Labs/livingproof-sim/blob/main/src/livingproof_sim/schemas/trial.schema.json) | the `run(trial)` and `run_with_robot(trial, robot)` mapping | `validate_trial(trial)` |
| [`values.schema.json`](https://github.com/Living-Proof-Labs/livingproof-sim/blob/main/src/livingproof_sim/schemas/values.schema.json) | one observation's `values` | `validate_values(values)` |
| livingproof-robot's control-targets schema | the targets `robot.control()` returns | `validate_targets(targets, robot_model)` |

The setup config requires `trial`, `world` and `robot`; every other key is optional. Unknown keys
are rejected (`additionalProperties: false`), so a typo
or an undeclared key fails instead of being silently ignored. A failure raises
`ContractValidationError`, a `ValueError` whose message names the bad key; its `key` attribute
is the dotted path (for example `base_pose.yaw`) and `unknown` is true for a key the schema does
not have. Mappings and tuples are accepted like JSON objects and arrays. `load_schema(name)`
returns a packaged schema. A runner validates before it calls the simulator, and a simulator
validates on entry.

`robot_model` is a `$ref` to the robot model schema defined once in livingproof-robot
(`ROBOT_MODEL_SCHEMA_ID`, `https://github.com/Living-Proof-Labs/livingproof-robot/schema/robot-model.schema.json`).
It is resolved offline through `livingproof_robot.schema_registry()`, from the schema packaged with
livingproof-robot, never fetched. `validate_setup` checks a config as JSON data: `media_dir` must
be a `str` (only `FakeSimulator` turns an `os.PathLike` into a string before it validates).

### Checking control targets

`validate_targets(targets, robot_model)` is for a simulator that applies what `robot.control()`
returns. `robot_model` is the setup config's `robot_model` (only its `actuators` list is read).
It checks, in this order, that:

0. `robot_model` is a mapping with a non-empty list of actuator names. Otherwise it raises with
   `key` `"robot_model.actuators"` and a message saying what is wrong (not a mapping, no
   `actuators`, not a list of names, or empty), even when `targets` is empty.
1. `targets` is a mapping from a non-empty string name to a number, by livingproof-robot's
   control-targets schema, resolved offline from the installed livingproof-robot. A boolean or
   a string is not a number.
2. every number is finite and fits a float: the schema's `number` also admits `nan`, `inf` and
   integers beyond the float range (such as `10**400`), which no simulator can apply, so this
   package refuses them.
3. every name is one of the model's actuators.

An empty mapping is valid (it keeps the previous targets). Failure raises
`ContractValidationError`, a `ValueError`, whose `key` is the bad actuator name and whose `unknown`
is true for a name the model does not have. The check needs livingproof-robot 2.0.0 or later, the first
release that ships the control-targets schema.

### Migrating to the schema-validated contract

The schemas arrived in livingproof-sim 2.0.0, a major release, and 3.0.0 checks `robot_model`
against livingproof-robot's robot model schema. A caller or simulator that worked with 1.x may
now be refused:

| Before | Now refused | Update to |
| --- | --- | --- |
| `setup({})` or a config without `trial`, `world` or `robot` | `setup config is missing required key 'trial'.` | Always pass `trial` (the trial name), `world` and `robot`; `world` and `robot` may be `None`. |
| A string world, for example `{"world": "hallway"}` | `setup config 'world': ...` | `{"id": "hallway", "version": "1"}`, `{"spec": <parsed document>, "sha256": <hex digest>}`, or `None`. |
| Any key the schemas do not declare, for example `backend` in the setup config or `trial` in the trial | `... has unknown key 'backend'` | Drop the key, or use the declared name (the trial's name is `name`). |
| A `media_dir` or `robot_model` of the wrong type passed to `FakeSimulator` | `ContractValidationError` with `key` set, instead of `TypeError` | Pass a path (`str` or `os.PathLike`) and a mapping. |
| `robot_model: None` (refused since 2.0.0) | `setup config 'robot_model': None is not of type 'object'` | Leave `robot_model` out when there is no model; it is optional but never `null`. |
| A partial `robot_model`, for example only `actuators` and `control_dt_s` (accepted by 2.0.0, refused from 3.0.0) | `setup config is missing required key 'robot_model.format'.` | Pass the whole `RobotModel.to_config()`: livingproof-robot's model schema requires all eight keys and allows no others. |
| A `pathlib.Path` `media_dir` passed to `validate_setup` | `setup config 'media_dir': ... is not of type 'string', 'null'` | Pass `str(path)`; `validate_setup` checks JSON data. |

To check a config before you call a simulator, call `validate_setup`, `validate_trial` or
`validate_values`, and in a simulator check `robot.control()` output with `validate_targets`;
read the error's `key`.

### Setup config

`setup(config)` receives a mapping. The contract only documents and passes these keys; it opens
no file.

| Key | Meaning |
| --- | --- |
| `trial` | Required. The trial being run. |
| `world` | Required. The world to set up: `{id, version}` (a named world), `{spec, sha256}` with optional `id` and `version` (the parsed world document and the SHA-256 of the bytes the runner read), or `null` for none. |
| `robot` | Required. The robot's name, or `null` for an open-loop run without a robot. |
| `robot_model` | Optional. The model the simulator should spawn, a mapping with the keys below. |
| `start` | Optional. The name of a pose place in the world where the simulator starts the robot's base, for example the scenario's start place. See [Start place](#start-place). |
| `media_dir` | Optional. Path of an existing directory the simulator may write trial media into, for example a screencast of the trial. See [Trial media](#trial-media). |

### Trial

| Key | Meaning |
| --- | --- |
| `name` | The trial's name. |
| `steps` | The number of control periods to run, a non-negative integer. |
| `command` | The mapping passed to `robot.control(sensors, command)` every period. |

`robot_model` is `RobotModel.to_config()` in the robot contract (`livingproof-robot`), and its
schema is livingproof-robot's robot model schema: every key below is required and no other key
is allowed. A simulator reads it as plain data. When the setup config has no `robot_model`, `run_with_robot` uses the robot's own `model().to_config()`.

| `robot_model` key | Meaning |
| --- | --- |
| `format` | Model file format, for example `"mjcf"`. |
| `path` | Path to the model file on this machine. |
| `sha256` | SHA-256 of that file. |
| `base_body` | Name of the robot's base body in the model. |
| `keyframe` | Optional name of a keyframe in the model. The simulator starts the robot from that keyframe's joint pose with the base at the `start` place of the setup config. |
| `actuators` | Actuator names, in the order the controller writes them. |
| `sensors` | Names of model sensors to return each control period. |
| `control_dt_s` | Control period in seconds; the run loop calls `control` once per period. |

### Start place

`start` is how a runner says where the robot begins. It is the name of a place of `type`
`"pose"` in the world (`position` plus `yaw_deg`), for example the `places.start` of the
scenario being run. A simulator that supports it puts the robot's base at that pose before the
run and keeps the model's own joint pose (its `keyframe`). When `start` is absent the simulator
chooses where the robot begins, as before, so existing runners are unaffected.

The setup config is refused with `ContractValidationError` and `key` `"start"` when `start` is
not a non-empty string, when there is no `world`, or when the world is a parsed document (`{spec,
sha256}`) whose `places` hold no pose place of that name. A world named only by `{id, version}`
cannot be read by `validate_setup`, so the simulator that builds it makes the same check. The
setup config is where it goes, not the trial, because the place is resolved against the `world` in
the same config and a refusal comes before any run. `FakeSimulator` validates it and records it in
`setup_configs`; it has no physics, so its base pose stays at the origin.

### Trial media

`media_dir` is how a runner asks for media of a trial. When the key is absent, or `None`, the
simulator writes no media. When it is present, the directory already exists, and the simulator
may write files into it during `run` or `run_with_robot`. It should not touch files it did not
write. Write each file under its final name only when it is complete, so a runner never records
a partial video. A simulator that ignores `media_dir` is still valid; the trial then has no
media.

A simulator that wrote a video lists it in the last observation's `values` as `media`: a list of
references with `role` `"video"` (the evidence role livingproof-verifier and livingproof-results
record it under), `path` relative to `media_dir` and a `video/*` `media_type`, plus optional
`codec`, `sha256`, `bytes`, `width`, `height`, `frames` and `duration_s`.

### Observation values in a robot loop

Lengths are in metres, angles in radians and time in seconds. Positions and orientations are in
the world's frame unless the schema says otherwise; `values.schema.json` gives each key's units
and frame, including the joint layouts of ball and free joints.

| `values` key | Returned by | Meaning |
| --- | --- | --- |
| `sensors` | every controlled simulator | Sensor name to a list of floats. |
| `joints` | every controlled simulator | Joint name to `{"position", "velocity"}`. |
| `base_pose` | every controlled simulator | `{"position": [x, y, z], "quaternion": [w, x, y, z]}` in the world's frame. |
| `contacts` | every controlled simulator | List of `{"geom_a", "geom_b", "depth"}`. |
| `actuator_targets` | the mock only | The last non-empty `actuator_targets` it received. |
| `robot_model` | the mock only | The `robot_model` in use: the setup config's, else the robot's own. |

A simulator that wrote trial media also adds `media` to the last observation (see
[Trial media](#trial-media)). The mock's open-loop `run` returns `status`, `simulator` and
`world` instead (see "The mock simulator").

The keys carry no scenario, route or grading terms.

## Ending a trial early

Decision ([livingproof-verifier#73](https://github.com/Living-Proof-Labs/livingproof-verifier/issues/73)):
only the runner ends a closed-loop trial early, when the robot crosses a boundary of the world
or the trial's outcome is settled. Ending early never discards the recording: the simulator
returns the observations up to the end and finishes its media. The time limit, the planned
`steps`, stays as the backstop. The simulator never ends a trial on its own. This replaces the
earlier evaluator stop (`StopRequest`, `StopRequested` and the `mission-failure` outcome), which
discarded the recording and is removed.

### Contract shape

| Name | Meaning |
| --- | --- |
| `EndRequest(reason, tick, detail="")` | The runner's end. `reason` is a slug, or slugs joined by `.`, matching `END_REASON_PATTERN`, such as `mission-done` or `left-world`. The runner owns the vocabulary. `tick` is the 1-based control period during which the runner ended the trial; that `control` call counts and none follows it. |
| `EndTrial(request)` | The exception the runner raises from `robot.control()` to end the trial. |
| `RunOutcome` | `completed`, `ended-early` or `execution-error`. |
| `RunResult` | `outcome`, `planned_steps`, `control_calls`, `end` and `error`. `to_record()` returns plain data to record with the run. |
| `classify_run(planned_steps=, control_calls=, ended=None, raised=None, observations=None)` | Classifies the end of a trial from the planned steps, the `control` calls the runner saw (a call that raised counts), the first end the runner raised, what `run_with_robot` raised and how many observations it returned. |

How it works, on both sides of the interface:

1. **Runner.** It wraps the robot it hands to `run_with_robot` and counts every `control` call.
   When it decides the trial is over, it keeps an `EndRequest` and raises `EndTrial(request)`
   instead of calling the robot. The first end is final: any later `control` call is counted
   and answered by raising `EndTrial` with the first request again.
2. **Simulator.** A `ControlledSimulator` catches `EndTrial`, makes no further `control` calls,
   finishes its media and returns the observations recorded so far: step 0 up to the
   observation the ending call received as `sensors`, so `tick` observations in all. A real
   simulator that writes trial media (sim-mujoco, for example) lists it as `media` on the last
   one, as for a full trial; `FakeSimulator` writes its media file but adds no `media`
   entries. It never raises `EndTrial` itself.
3. **Runner.** It calls `stop()` on the simulator, then `classify_run` with the call count, the
   first end as `ended` and the number of returned observations, and records the result.

### Outcomes

| Runner end | What happened | Outcome |
| --- | --- | --- |
| none | `run_with_robot` returned after exactly `planned_steps` calls (and, when counted, `planned_steps + 1` observations) | `completed` |
| none | fewer or more calls, or another observation count | `execution-error` |
| none | `run_with_robot` raised anything, including an `EndTrial` | `execution-error` |
| ended on tick `n`, `n <= planned_steps` | `run_with_robot` returned after exactly `n` calls (and, when counted, `n` observations) | `ended-early`, with the end recorded |
| ended on tick `n` | `run_with_robot` raised, including letting `EndTrial` propagate | `execution-error` |
| ended on tick `n` | more or fewer than `n` calls, or another observation count | `execution-error` |
| ended on tick `n`, `n > planned_steps` | any | `execution-error` |

An infrastructure failure is always an execution error, and it carries an `error` message.

## The mock simulator

`FakeSimulator` returns two observations by default. Step 0 has the values
`{"status": "ready", "simulator": "mock", "world": <the world passed to setup, or None>}`
and step 1 has `{"status": "done"}`. Observations passed to the constructor are returned
untouched.

`setup` checks the config with `validate_setup`, `run` and `run_with_robot` check the trial with
`validate_trial`, and every observation the mock builds is checked with `validate_values`, so an
unknown key raises `ContractValidationError` before anything is recorded.

When the setup config has a `media_dir`, each `run` and `run_with_robot` first writes
`mock-media.txt` (`MOCK_MEDIA_FILE` in `livingproof_sim.contract`) into it: one line of plain
text naming the trial. It is not a video and the mock lists no `media`, so a runner records
nothing from it. `setup` accepts a `str` or `os.PathLike` `media_dir` (recorded as a string) and
raises `ContractValidationError` with `key` `"media_dir"` if it is not a path or
is not an existing directory. Without `media_dir` the mock writes nothing.

`FakeSimulator` is a `ControlledSimulator`. `run_with_robot` returns the initial observation
(step 0, time 0) followed by one observation per control period (step `n`, time `n *
control_dt_s`), `steps` periods in all (default 3). Before each period it calls
`robot.control(sensors, command)` once, passing the previous observation's `values`, and records
the call in `control_calls` as `{"tick", "time_s", "sensors", "command"}`, so a reader can check
the order and timing. Its `values` have `sensors` (`[0.0]` for each sensor in the model), `joints`
(each actuator at its last target, velocity `0.0`), a base pose at the origin, no contacts, the
last `actuator_targets` and the `robot_model` in use, so a reader of a run can see the model
arrived. `control_dt_s` comes from the setup config's `robot_model`, else the robot's own model,
else `0.02`. `setup` validates the config first, so a `robot_model` that is not a mapping raises
`ContractValidationError` with `key` `"robot_model"`; it then raises `ValueError` if
`control_dt_s` is not a positive number; `run_with_robot` raises `TypeError` for a robot
without `model` and `control` or for non-numeric targets. It always runs every planned period
unless `control` raises. When `control` raises `EndTrial`, the ending call is the last entry in
`control_calls` and `run_with_robot` returns the observations up to the one that call received.
