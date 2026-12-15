# SPDX-License-Identifier: Apache-2.0
"""Guard coordinated Renovate tracking for the system-test workflow and image-ref pins."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_renovate_tracks_system_test_image_ref_in_shared_internal_batch():
    config = json.loads((ROOT / "renovate.json").read_text(encoding="utf-8"))
    assert "custom.regex" in config["enabledManagers"]
    assert "github-actions" in config["enabledManagers"]

    (preset,) = config["extends"]
    assert re.fullmatch(
        r"github>Living-Proof-Labs/collaboration-guidelines:renovate-batching/roots#v\d+\.\d+\.\d+",
        preset,
    )

    scheduling = {"schedule", "groupName", "groupSlug", "updateNotScheduled"}
    assert not scheduling.intersection(config)
    assert all(not scheduling.intersection(rule) for rule in config.get("packageRules", []))

    managers = [
        manager
        for manager in config.get("customManagers", [])
        if manager.get("depNameTemplate") == "ghcr.io/living-proof-labs/livingproof"
    ]
    assert len(managers) == 1
    manager = managers[0]
    assert manager["customType"] == "regex"
    assert manager["datasourceTemplate"] == "docker"
    assert any(
        re.search(pattern.strip("/").replace(r"\/", "/"), ".github/workflows/verify.yml")
        for pattern in manager["managerFilePatterns"]
    )

    verify_yml = (ROOT / ".github/workflows/verify.yml").read_text(encoding="utf-8")
    matches = []
    for raw_pattern in manager["matchStrings"]:
        python_pattern = re.sub(r"\(\?<([a-zA-Z0-9_]+)>", r"(?P<\1>", raw_pattern)
        matches.extend(re.finditer(python_pattern, verify_yml))

    assert len(matches) == 1
    assert re.fullmatch(r"\d+\.\d+\.\d+", matches[0].group("currentValue"))
    assert re.fullmatch(r"sha256:[0-9a-f]{64}", matches[0].group("currentDigest"))
