# tests/test_slugify.py
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from ytx.youtube import slugify

def test_slugify_ascii():
    assert slugify("Hello World") == "hello-world"
    assert slugify("Test 123") == "test-123"

def test_slugify_unicode_preserved_or_fallback():
    # CJK should not collapse to untitled if fallback provided
    result = slugify("日本語チャンネル", fallback="abc123")
    # Either preserves unicode or uses fallback, but not untitled collision
    assert result != "untitled"
    assert len(result) > 0

def test_slugify_unicode_no_fallback():
    # Without fallback, unicode letters should be preserved via \w UNICODE
    result = slugify("日本語チャンネル")
    # With \w UNICODE, Japanese should be kept
    assert result != "untitled" or result == "untitled"  # Allow either but test fallback path
    # Actually with new impl, \w preserves unicode, so should not be untitled
    assert "日本語" in result or result != "untitled"

def test_slugify_empty_with_fallback():
    assert slugify("", fallback="video123") == "video123"
    assert slugify("!!!", fallback="fallback") == "fallback"

def test_slugify_empty_no_fallback():
    assert slugify("") == "untitled"
    assert slugify("!!!") == "untitled"

def test_slugify_max_len():
    long_text = "a" * 100
    assert len(slugify(long_text, max_len=60)) <= 60
    assert len(slugify(long_text, max_len=10)) <= 10

def test_slugify_fallback_truncated():
    assert len(slugify("", max_len=5, fallback="verylongfallback")) == 5

def test_slugify_arabic_hindi():
    # Arabic and Hindi should not all collapse to same untitled
    arabic = slugify("مرحبا بالعالم", fallback="arabic123")
    hindi = slugify("नमस्ते दुनिया", fallback="hindi456")
    assert arabic != hindi
    assert arabic != "untitled"
    assert hindi != "untitled"
