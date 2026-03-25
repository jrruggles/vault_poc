from __future__ import annotations

from pathlib import Path

from video_consumer import ConsumerConfig
from video_consumer import resolve_video_url
from video_publisher import presign_download_cloudflare


class _FakeCloudflareClient:
    def generate_presigned_url(self, _method, *, Params, ExpiresIn):
        return f"https://example.invalid/{Params['Bucket']}/{Params['Key']}?exp={ExpiresIn}"


def test_presign_download_cloudflare_with_mock(monkeypatch) -> None:
    monkeypatch.setattr("video_publisher.create_cloudflare_client", lambda _cfg: _FakeCloudflareClient())
    payload = presign_download_cloudflare(
        object_key="count-source/source/input.mp4",
        cloudflare={"bucket": "video-assets", "url_ttl_seconds": 300},
    )
    assert payload["bucket"] == "video-assets"
    assert payload["expires_in_seconds"] == 300
    assert payload["download_url"].startswith("https://example.invalid/")


def test_resolve_video_url_from_consumer_config(tmp_path: Path) -> None:
    path = tmp_path / "consumer-config.toml"
    c = ConsumerConfig.load(path)
    c.set_source(
        object_key="count-source/source/input.mp4",
        presigned_url="https://example.invalid/video.mp4",
        expires_at_epoch=4102444800,  # 2100-01-01 UTC
    )
    c.save()
    resolved = resolve_video_url(None, path)
    assert resolved["source"] == "consumer-config"
    assert resolved["video_url"] == "https://example.invalid/video.mp4"
