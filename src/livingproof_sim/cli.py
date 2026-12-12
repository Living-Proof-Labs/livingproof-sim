# SPDX-License-Identifier: Apache-2.0
"""CLI entry point for livingproof-sim."""

import json

import click

from livingproof_sim import FakeSimulator, __version__, available_sims


@click.group(name="sim")
@click.version_option(version=__version__, prog_name="livingproof-sim")
def sim() -> None:
    """Simulation backend contract and deterministic test doubles."""


@sim.command("list")
def list_sims() -> None:
    """Print installed simulator names, one per line."""
    names = available_sims()
    click.echo("\n".join(names) if names else "none installed")


@sim.command("probe-fake")
def probe_fake() -> None:
    """Run a deterministic in-memory FakeSimulator trial and print observations."""
    fake = FakeSimulator()
    fake.setup({"trial": "probe", "world": None, "robot": None})
    observations = fake.run({"name": "probe"})
    fake.stop()
    click.echo(
        json.dumps(
            [
                {"step": obs.step, "time_s": obs.time_s, "values": obs.values}
                for obs in observations
            ],
            indent=2,
        )
    )
