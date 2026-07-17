import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from ytx.notify import _sanitize, _esc

def test_sanitize_strips_newlines():
    assert "\n" not in _sanitize("hello\nworld")
    assert "\r" not in _sanitize("hello\rworld")

def test_sanitize_strips_backticks_semicolons():
    result = _sanitize('hello `world`; test')
    assert "`" not in result
    assert ";" not in result

def test_sanitize_strips_control_chars():
    result = _sanitize("hello\x00\x01world")
    assert "\x00" not in result

def test_esc_quotes():
    assert _esc('hello "world"') == 'hello \\"world\\"'
    assert _esc("a\\b") == "a\\\\b"

def test_notify_truncation():
    # Test that long messages are truncated by char count, not bytes
    long_msg = "a" * 100
    sanitized = _sanitize(long_msg)
    # notify should truncate to 80 chars with ...
    # We test _sanitize preserves length, truncation happens in notify
    assert len(sanitized) == 100
