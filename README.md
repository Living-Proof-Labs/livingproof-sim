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
