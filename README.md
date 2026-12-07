# Living Proof Sim

Python interfaces and deterministic test doubles for simulation backends. The contract covers setting up, running, and stopping a trial and returning its observations. It does not define robot behavior or grade a trial.

[Verifier](https://github.com/Living-Proof-Labs/livingproof-verifier) tests against a fake simulator without launching a physics engine. [MuJoCo](https://github.com/Living-Proof-Labs/livingproof-sim-mujoco) and [Gazebo](https://github.com/Living-Proof-Labs/livingproof-sim-gazebo) are implementation targets. Robot inputs and capabilities belong in the [robot contract](https://github.com/Living-Proof-Labs/livingproof-robot).

Status: scope only; interfaces and test doubles are not yet implemented.
