import sys
import json
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from ytx.state import State

def test_mark_seen_and_seen():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "state.json"
        state = State(path)
        assert len(state.seen) == 0
        state.mark_seen("abc123")
        assert "abc123" in state.seen
        state.mark_seen("def456")
        assert len(state.seen) == 2

def test_mark_seen_duplicate_noop():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "state.json"
        state = State(path)
        state.mark_seen("abc123")
        state.mark_seen("abc123")
        assert len(state.seen) == 1

def test_corrupt_json_backup_and_raise():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "state.json"
        path.write_text("{ invalid json")
        try:
            state = State(path)
            assert False, "Should have raised RuntimeError"
        except RuntimeError as e:
            assert "corrupt" in str(e).lower()
            assert "backup" in str(e).lower()
            # Backup file should exist
            backups = list(Path(tmp).glob("state.corrupt.*.json"))
            assert len(backups) == 1
            assert "invalid json" in backups[0].read_text()

def test_sorted_ids():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "state.json"
        state = State(path)
        state.mark_seen("zebra")
        state.mark_seen("apple")
        state.mark_seen("middle")
        data = json.loads(path.read_text())
        assert data["seen_video_ids"] == sorted(data["seen_video_ids"])

def test_atomic_save():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "state.json"
        state = State(path)
        state.mark_seen("test123")
        assert path.exists()
        # No tmp file left
        assert not list(Path(tmp).glob("*.tmp"))
