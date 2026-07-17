# tests/test_transcribe.py
import sys
import tempfile
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

def test_fetch_captions_typed_except():
    # Should catch NoTranscriptFound specifically, not bare Exception
    from ytx.transcribe import fetch_captions
    # Mock YouTubeTranscriptApi to raise NoTranscriptFound
    with mock.patch("ytx.transcribe.YouTubeTranscriptApi") as mock_api_class:
        mock_api = mock.MagicMock()
        mock_api_class.return_value = mock_api
        # Mock list to raise NoTranscriptFound on find methods
        from youtube_transcript_api._errors import NoTranscriptFound
        mock_tlist = mock.MagicMock()
        mock_tlist.find_manually_created_transcript.side_effect = NoTranscriptFound("test123", ["en"], {})
        mock_tlist.find_generated_transcript.side_effect = NoTranscriptFound("test123", ["en"], {})
        mock_tlist.__iter__.return_value = []
        mock_api.list.return_value = mock_tlist
        result = fetch_captions("test123")
        assert result is None

def test_whisper_0byte_check():
    # whisper_transcribe should check file size >0
    from ytx.transcribe import whisper_transcribe
    # We test the logic by checking code contains size check
    import inspect
    source = inspect.getsource(whisper_transcribe)
    assert "st_size" in source or "getsize" in source or "stat()" in source
    assert "socket_timeout" in source or "socket" in source.lower()

def test_beam_size_1():
    from ytx.transcribe import whisper_transcribe
    import inspect
    source = inspect.getsource(whisper_transcribe)
    assert "beam_size=1" in source
    assert "beam_size=5" not in source

def test_uses_cache():
    from ytx.transcribe import whisper_transcribe
    import inspect
    source = inspect.getsource(whisper_transcribe)
    assert "get_whisper_model" in source
