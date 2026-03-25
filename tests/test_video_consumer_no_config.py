from __future__ import annotations

from pathlib import Path

from video_consumer import ConsumerConfig
from video_consumer import resolve_video_url


def test_consumer_config_load_missing_file(tmp_path: Path) -> None:
    missing = tmp_path / "consumer-config.toml"
    config = ConsumerConfig.load(missing)
    assert config.path == missing
    assert config.source == {}


def test_resolve_video_url_without_consumer_config(tmp_path: Path) -> None:
    missing = tmp_path / "consumer-config.toml"
    result = resolve_video_url("https://example.com/video.mp4", missing)
    assert result["video_url"] == "https://example.com/video.mp4"
    assert result["source"] == "input.video_url"
