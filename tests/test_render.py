# tests/test_render.py
import sys
import tempfile
from pathlib import Path
from datetime import datetime, timezone
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from ytx.youtube import VideoMeta
from ytx.render import _yaml_str, output_path, atomic_write, render_markdown
import yaml

def make_meta(title="Test Title", channel="Test Channel", video_id="abc123"):
    return VideoMeta(
        video_id=video_id,
        title=title,
        channel=channel,
        published_at=datetime(2024, 1, 15, 12, 0, 0, tzinfo=timezone.utc),
        description="desc",
        url=f"https://www.youtube.com/watch?v={video_id}",
    )

def test_yaml_str_newlines():
    s = "Title with\nnewline"
    result = _yaml_str(s)
    # Should be valid YAML when parsed
    parsed = yaml.safe_load(f"key: {result}")
    assert parsed["key"] == s

def test_yaml_str_quotes():
    s = 'Title with "quotes" and \\ backslash'
    result = _yaml_str(s)
    parsed = yaml.safe_load(f"key: {result}")
    assert parsed["key"] == s

def test_yaml_str_booleans():
    for s in ["true", "false", "yes", "no", "null"]:
        result = _yaml_str(s)
        parsed = yaml.safe_load(f"key: {result}")
        # Should remain string, not boolean
        assert isinstance(parsed["key"], str)
        assert parsed["key"] == s

def test_output_path_no_collision():
    with tempfile.TemporaryDirectory() as tmp:
        out_dir = Path(tmp)
        meta = make_meta()
        path = output_path(out_dir, meta)
        assert not path.exists()
        assert path.name.startswith("2024-01-15")

def test_output_path_collision():
    with tempfile.TemporaryDirectory() as tmp:
        out_dir = Path(tmp)
        meta = make_meta(video_id="vid1")
        path1 = output_path(out_dir, meta)
        path1.write_text("content1")
        # Second call with same title/channel/date should give -2
        meta2 = make_meta(video_id="vid2")
        path2 = output_path(out_dir, meta2)
        assert path2 != path1
        assert "-2" in path2.name
        path2.write_text("content2")
        # Third should give -3
        meta3 = make_meta(video_id="vid3")
        path3 = output_path(out_dir, meta3)
        assert "-3" in path3.name

def test_output_path_100_collisions_fallback_to_video_id():
    with tempfile.TemporaryDirectory() as tmp:
        out_dir = Path(tmp)
        base_meta = make_meta()
        base_path = output_path(out_dir, base_meta)
        base_path.write_text("base")
        # Create 99 more collisions (-2 to -100)
        for i in range(2, 101):
            p = out_dir / f"{base_path.stem}-{i}.md"
            p.write_text(f"content {i}")
        # Next should fallback to video_id
        meta = make_meta(video_id="unique123")
        path = output_path(out_dir, meta)
        assert "unique123" in path.name

def test_atomic_write():
    with tempfile.TemporaryDirectory() as tmp:
        out_dir = Path(tmp)
        path = out_dir / "test.md"
        atomic_write(path, "hello world")
        assert path.read_text() == "hello world"
        # No tmp file left
        assert not list(out_dir.glob("*.tmp"))
        # Overwrite
        atomic_write(path, "new content")
        assert path.read_text() == "new content"

def test_render_markdown_valid_yaml():
    meta = make_meta(title='Title with "quotes" and\nnewline', channel="Channel: test")
    md = render_markdown(meta, "## TL;DR\n- point", source="captions", raw_chars=100)
    # Extract frontmatter
    parts = md.split("---\n")
    assert len(parts) >= 3
    frontmatter = parts[1]
    # Should parse as valid YAML
    data = yaml.safe_load(frontmatter)
    assert data["title"] == meta.title
    assert data["channel"] == meta.channel
