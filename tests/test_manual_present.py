# SPDX-License-Identifier: Apache-2.0
"""Fail if the repository manual scaffold or Pages deploy workflow is removed."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_repository_manual_is_present() -> None:
    for rel in (
        "docs/index.md",
        "docs/contribute.md",
        "docs/simulators.md",
        "tools/manual/build.py",
        "tools/manual/mkdocs.yml",
        ".github/workflows/manual.yml",
    ):
        assert (ROOT / rel).is_file(), f"missing manual file: {rel}"
    shared = "Living-Proof-Labs/living-proof-labs.github.io/.github/actions/build-manual@"
    manual_yml = (ROOT / ".github/workflows/manual.yml").read_text()
    assert shared in manual_yml, "manual.yml must use shared build-manual action"
    release_yml = (ROOT / ".github/workflows/release.yml").read_text()
    assert shared in release_yml, "release.yml must use shared build-manual action"
    assert "deploy-docs:" in release_yml, "missing deploy-docs job in release.yml"


def test_simulator_page_documents_discovery() -> None:
    page = (ROOT / "docs/simulators.md").read_text()
    for phrase in ("livingproof.sims", "load_sim", "describe_sim", "livingproof sim list"):
        assert phrase in page, f"docs/simulators.md does not mention {phrase}"
    nav = (ROOT / "tools/manual/mkdocs.yml").read_text()
    assert "docs/simulators.md" in nav
