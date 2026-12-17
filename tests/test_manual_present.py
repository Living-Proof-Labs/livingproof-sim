# SPDX-License-Identifier: Apache-2.0
"""Fail if the repository manual scaffold or Pages deploy workflow is removed."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"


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


def test_pages_deploys_use_shared_action_and_attempt_scoped_artifacts() -> None:
    expected_name = "github-pages-${{ github.run_attempt }}"
    shared_deploy = "Living-Proof-Labs/living-proof-labs.github.io/.github/actions/deploy-pages@"
    for workflow_name in ("manual.yml", "manual-previews.yml", "release.yml"):
        text = (WORKFLOWS / workflow_name).read_text()
        assert not re.search(r"uses:\s+actions/deploy-pages@", text), workflow_name
        assert not re.search(r"uses:\s+actions/upload-pages-artifact@", text), workflow_name
        assert f"artifact-name: {expected_name}" in text, workflow_name
        if workflow_name in ("manual-previews.yml", "release.yml"):
            assert shared_deploy in text, workflow_name
            assert f"artifact_name: {expected_name}" in text, workflow_name

