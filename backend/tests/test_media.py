import pytest

from app.services.media import validate_public_url, write_srt


@pytest.mark.parametrize("url", ["https://youtube.com/watch?v=abc", "https://youtu.be/abc"])
def test_accepts_supported_video_hosts(url, monkeypatch):
    monkeypatch.setattr("app.services.media.socket.getaddrinfo", lambda *args: [(None, None, None, None, ("8.8.8.8", 0))])
    validate_public_url(url)


@pytest.mark.parametrize("url", ["file:///etc/passwd", "https://127.0.0.1/video", "https://example.com/video", "https://user:pass@youtube.com/video"])
def test_rejects_unsafe_or_unsupported_urls(url):
    with pytest.raises(ValueError):
        validate_public_url(url)


def test_rejects_supported_hostname_resolving_to_private_address(monkeypatch):
    monkeypatch.setattr("app.services.media.socket.getaddrinfo", lambda *args: [(None, None, None, None, ("127.0.0.1", 0))])
    with pytest.raises(ValueError, match="non-public"):
        validate_public_url("https://youtube.com/watch?v=abc")


def test_srt_keeps_unicode_and_offsets_clip_time(tmp_path):
    output = tmp_path / "caption.srt"
    write_srt([{"start": 12.2, "end": 14.0, "text": "ગુજરાતી नमस्ते"}], 10, 20, output)
    content = output.read_text(encoding="utf-8")
    assert "00:00:02,200 --> 00:00:04,000" in content
    assert "ગુજરાતી नमस्ते" in content
