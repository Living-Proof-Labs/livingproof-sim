# Agent instructions

<!-- renovate: guidelines -->
[collaboration-guidelines v10.0.11](https://github.com/Living-Proof-Labs/collaboration-guidelines/blob/v10.0.11/AGENTS.md)
applies, with its procedures, to every change in this repository.
Resolved adoption commit: `6bd455d9cebef4d2b680e861d342f9e16fecb1c1`.

Local additions:
- This repository provides the `livingproof-sim` distribution, Python
  interfaces and deterministic test doubles for simulation backends, and its
  `sim` entry point under `livingproof.commands`.
- Do not depend on the `livingproof` umbrella CLI, physics engines, or vendor SDKs.
- Original repository content is Apache-2.0.
- Use `task setup` and `task verify`.
- Substantive changes stay in a draft pull request until independent review.
- Do not enable new registry/security permissions or alter organization settings.
