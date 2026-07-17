# tests/test_cache.py
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

def test_cache_module_exists():
    from ytx import cache
    assert hasattr(cache, "get_whisper_model")
    assert hasattr(cache, "get_youtube_client")
    assert hasattr(cache, "clear_cache")

def test_youtube_client_caching():
    from ytx.cache import get_youtube_client, clear_cache
    clear_cache()
    # Mock test - same api_key returns same instance
    # We can't call real API without key, so test structure
    # Use dummy key, build will be called but we test caching logic via mock
    import unittest.mock as mock
    with mock.patch("ytx.cache.build") as mock_build:
        mock_client = mock.MagicMock()
        mock_build.return_value = mock_client
        c1 = get_youtube_client("test_key_123")
        c2 = get_youtube_client("test_key_123")
        assert c1 is c2
        assert mock_build.call_count == 1
        c3 = get_youtube_client("different_key")
        assert mock_build.call_count == 2

def test_clear_cache():
    from ytx.cache import clear_cache, _whisper_models, _youtube_clients
    clear_cache()
    import unittest.mock as mock
    with mock.patch("ytx.cache.build") as mock_build:
        mock_build.return_value = mock.MagicMock()
        from ytx.cache import get_youtube_client
        get_youtube_client("key1")
        assert len(_youtube_clients) == 1
        clear_cache()
        assert len(_youtube_clients) == 0
        assert len(_whisper_models) == 0
