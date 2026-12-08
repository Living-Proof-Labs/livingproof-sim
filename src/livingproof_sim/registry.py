# SPDX-License-Identifier: Apache-2.0
"""Resolve an installed simulator by name.

Providers register a zero-argument callable under the ``livingproof.sims``
entry-point group. Names follow the Living Proof plugin convention
(``[a-z][a-z0-9-]*``). Discovery reads distribution metadata and does not
import a provider until that name is loaded.

An entry point whose name does not match the convention is silently skipped:
``available_sims()`` does not list it and ``load_sim`` / ``describe_sim`` cannot
select it. A provider failure while importing, loading or calling the factory,
including a ``BaseException`` such as ``SystemExit``, is raised as
``SimResolutionError``; only ``KeyboardInterrupt`` propagates unchanged.
"""

import re
from dataclasses import dataclass
from importlib.metadata import EntryPoint, entry_points

from livingproof_sim.contract import Simulator

_GROUP = "livingproof.sims"
_NAME = re.compile(r"[a-z][a-z0-9-]*")


class SimResolutionError(LookupError):
    """A simulator name could not be resolved to a Simulator."""


@dataclass(frozen=True)
class SimInfo:
    """Where an installed simulator comes from, read without importing it."""

    name: str
    distribution: str
    version: str
    entry_point: str


def available_sims() -> list[str]:
    """Return installed simulator names, sorted, without importing providers.

    Entry points whose names do not match ``[a-z][a-z0-9-]*`` are silently
    skipped, so a provider registered under an invalid name is not listed.
    """
    return sorted(_providers())


def load_sim(name: str) -> Simulator:
    """Return a new Simulator from the installed provider for ``name``."""
    entry = _select(name)
    try:
        factory = entry.load()
    except KeyboardInterrupt:
        raise
    except BaseException as exc:
        raise _load_error(name, exc) from exc
    if not callable(factory):
        raise SimResolutionError(f"Simulator {name!r} provider {entry.value!r} is not callable.")
    try:
        sim = factory()
    except KeyboardInterrupt:
        raise
    except BaseException as exc:
        raise _load_error(name, exc) from exc
    if not isinstance(sim, Simulator):
        raise SimResolutionError(
            f"Simulator {name!r} provider {entry.value!r} did not return a Simulator."
        )
    return sim


def describe_sim(name: str) -> SimInfo:
    """Describe the installed provider for ``name`` without importing it."""
    entry = _select(name)
    dist = entry.dist
    version = dist.version if dist is not None else None
    if dist is None or not dist.name or not version:
        raise SimResolutionError(
            f"Simulator {name!r} provider {entry.value!r} has no distribution metadata."
        )
    return SimInfo(
        name=name,
        distribution=dist.name,
        version=version,
        entry_point=entry.value,
    )


def _select(name: str) -> EntryPoint:
    if not isinstance(name, str) or _NAME.fullmatch(name) is None:
        raise SimResolutionError(
            f"Invalid simulator name {name!r}. Names must match [a-z][a-z0-9-]*."
        )
    entries = _providers().get(name, [])
    if not entries:
        available = available_sims()
        listed = ", ".join(available) if available else "none installed"
        raise SimResolutionError(f"Unknown simulator {name!r}. Available simulators: {listed}.")
    if len(entries) != 1:
        details = ", ".join(_provider_label(entry) for entry in _sorted_entries(entries))
        raise SimResolutionError(f"Multiple distributions provide simulator {name!r}: {details}.")
    return entries[0]


def _load_error(name: str, exc: BaseException) -> SimResolutionError:
    return SimResolutionError(f"Cannot load simulator {name!r}: {type(exc).__name__}: {exc}")


def _providers() -> dict[str, list[EntryPoint]]:
    found: dict[str, list[EntryPoint]] = {}
    for entry in entry_points(group=_GROUP):
        if _NAME.fullmatch(entry.name):
            found.setdefault(entry.name, []).append(entry)
    return found


def _sorted_entries(entries: list[EntryPoint]) -> list[EntryPoint]:
    return sorted(entries, key=lambda entry: (_dist_name(entry), entry.value))


def _dist_name(entry: EntryPoint) -> str:
    dist = entry.dist
    if dist is None or not dist.name:
        return "unknown"
    return dist.name


def _provider_label(entry: EntryPoint) -> str:
    return f"{_dist_name(entry)} ({entry.value})"
