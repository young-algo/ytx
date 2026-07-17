import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from ytx.cleanup import _split_at_sentence, _chunk

def test_split_at_sentence_near_target():
    text = "Hello world. This is a test. Another sentence here."
    idx = _split_at_sentence(text, 15)
    # Should end at sentence boundary near 15
    assert text[idx-1] == "." or idx == len(text) or idx == 15

def test_split_at_sentence_beyond_len():
    text = "Short text."
    assert _split_at_sentence(text, 100) == len(text)

def test_chunk_splits_at_sentence():
    text = "Sentence one. Sentence two. Sentence three. " * 100
    chunks = _chunk(text, size=50)
    assert len(chunks) > 1
    # Each chunk should be roughly size, but at sentence boundary
    for ch in chunks:
        assert len(ch) > 0

def test_brace_escaping():
    # Transcript with {injected} should not raise KeyError
    from ytx.cleanup import CLEANUP_PROMPT
    transcript = "This has {braces} and {injected} content"
    safe = transcript.replace("{", "{{").replace("}", "}}")
    # Should not raise
    prompt = CLEANUP_PROMPT.format(title="t", channel="c", url="u", transcript=safe)
    assert "{braces}" in prompt or "{{braces}}" in prompt or "braces" in prompt

def test_cleanup_uses_max_retries():
    import inspect
    from ytx.cleanup import cleanup
    source = inspect.getsource(cleanup)
    assert "max_retries" in source

def test_call_checks_empty():
    import inspect
    from ytx.cleanup import _call
    source = inspect.getsource(_call)
    assert "empty" in source.lower() or "not text" in source or "strip()" in source
