import os
import tempfile
from pathlib import Path
import pytest

_TEST_ROOT = Path(tempfile.mkdtemp(prefix="ca_workforce_test_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TEST_ROOT / 'test.db').as_posix()}"
os.environ["STORAGE_DIR"] = str(_TEST_ROOT / "storage")


@pytest.fixture(scope="session", autouse=True)
def _cleanup_test_dir():
    yield
