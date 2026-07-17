import sys
import logging
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

def test_setup_logging_guard():
    from ytx.cli import _setup_logging
    import inspect
    source = inspect.getsource(_setup_logging)
    # Should check hasHandlers or handlers
    assert "hasHandlers" in source or "handlers" in source

def test_handle_fetch_error_decorator_exists():
    from ytx.cli import handle_fetch_error
    assert callable(handle_fetch_error)

def test_run_uses_atomic_write():
    from ytx.run import process_video
    import inspect
    source = inspect.getsource(process_video)
    assert "atomic_write" in source
