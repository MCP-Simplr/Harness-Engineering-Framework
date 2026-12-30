"""Make scripts/ importable (check_layout, new_project, layout/) and share generated-repo fixtures."""
import shutil
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS_DIR))

from layout.deploy_workflow import WORKFLOW  # noqa: E402  (needs the sys.path line above)
from new_project import create_project  # noqa: E402


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A repo root holding a freshly generated demo_agent, store_agent (--db), tools_agent (--mcp) and demo_app."""
    create_project("agent", "demo", with_db=False, root=tmp_path)
    create_project("agent", "store", with_db=True, root=tmp_path)
    create_project("agent", "tools", with_db=False, root=tmp_path, with_mcp=True)
    create_project("app", "demo", with_db=False, root=tmp_path)
    return tmp_path


@pytest.fixture
def deploying_repo(tmp_path: Path) -> Path:
    """Like `repo`, but with this template's deploy workflow, so new agents are added to its settings block."""
    (tmp_path / WORKFLOW).parent.mkdir(parents=True)
    shutil.copyfile(SCRIPTS_DIR.parent / WORKFLOW, tmp_path / WORKFLOW)
    create_project("agent", "demo", with_db=False, root=tmp_path)
    create_project("agent", "store", with_db=True, root=tmp_path)
    create_project("agent", "tools", with_db=False, root=tmp_path, with_mcp=True)
    create_project("app", "demo", with_db=False, root=tmp_path)
    return tmp_path
