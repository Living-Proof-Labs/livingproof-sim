# Simulators

A runner finds a simulator by name, the way it finds a robot, and never imports a concrete
simulator. Providers register under the `livingproof.sims` entry-point group.

## Register a simulator

A simulator package registers a zero-argument callable that returns a `Simulator`
(`setup(config)`, `run(trial)` and `stop()`). Names match `[a-z][a-z0-9-]*`.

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
provider fails to load, is not callable, or returns something that is not a `Simulator`.

`livingproof sim list` prints the installed simulator names, one per line.

## The mock simulator

`FakeSimulator` returns two observations by default. Step 0 has the values
`{"status": "ready", "simulator": "mock", "world": <the world passed to setup, or None>}`
and step 1 has `{"status": "done"}`. Observations passed to the constructor are returned
untouched.
