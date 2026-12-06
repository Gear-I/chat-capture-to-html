"""scripts/release_check.py: what the Release workflow checks before it builds."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import release_check  # noqa: E402

from chat_capture_to_html import __version__  # noqa: E402


def _tree(tmp_path, py="1.2.3", init="1.2.3", notes="Notes.\n"):
    (tmp_path / "chat_capture_to_html").mkdir(parents=True)
    (tmp_path / "pyproject.toml").write_text(f'[project]\nname = "x"\nversion = "{py}"\n')
    (tmp_path / "chat_capture_to_html" / "__init__.py").write_text(f'__version__ = "{init}"\n')
    if notes is not None:
        (tmp_path / "docs" / "releases").mkdir(parents=True)
        (tmp_path / "docs" / "releases" / "1.2.3.md").write_text(notes)
    return tmp_path


def test_a_matching_version_with_notes_is_ready(tmp_path):
    assert release_check.problems("1.2.3", _tree(tmp_path)) == []


def test_each_problem_is_reported(tmp_path):
    found = release_check.problems("1.2.3", _tree(tmp_path, py="1.2.2", init="1.2.4", notes=None))
    assert any("pyproject.toml has version 1.2.2" in p for p in found)
    assert any("__init__.py has version 1.2.4" in p for p in found)
    assert any("no release notes" in p for p in found)
    assert release_check.problems("1.2.3", _tree(tmp_path / "b", notes=" \n")) == \
        ["release notes are empty: docs/releases/1.2.3.md"]


def test_only_a_plain_version_passes(tmp_path):
    root = _tree(tmp_path)
    for bad in ["1.2", "1.2.3\nGITHUB_TOKEN=x", "1.2.3; rm -rf /", "../1.2.3"]:
        assert release_check.problems(bad, root), bad


def test_this_checkout_has_notes_for_its_version():
    assert release_check.problems(__version__) == []
    assert release_check.main([f"v{__version__}"]) == 0
