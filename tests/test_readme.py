# SPDX-License-Identifier: Apache-2.0
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_readme_reflects_implemented_package():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "not yet implemented" not in readme.lower()
    assert "Simulator" in readme
    assert "FakeSimulator" in readme
