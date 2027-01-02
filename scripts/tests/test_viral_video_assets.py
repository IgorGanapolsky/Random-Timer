"""Contract tests for the Random Tactical Timer viral video studio, landing page embed, and Apify intel CLI."""

from __future__ import annotations

import json
from pathlib import Path
import pytest

from scripts import apify_viral_intel, build_viral_videos

ROOT = Path(__file__).resolve().parents[2]


def test_landing_page_embeds_explainer_video_and_schema() -> None:
    html = (ROOT / "marketing/site/index.html").read_text(encoding="utf-8")
    assert 'src="assets/explainer-16x9.mp4"' in html
    assert 'poster="assets/explainer-poster.jpg"' in html
    assert 'src="assets/explainer.vtt"' in html
    assert '"@type": "VideoObject"' in html
    assert 'id="watch"' in html


def test_readme_embeds_explainer_preview_and_watch_cta() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "screenshots/explainer-preview.gif" in readme
    assert "https://igorganapolsky.github.io/Random-Timer/#watch" in readme
    assert "scripts/build_viral_videos.py" in readme


def test_explainer_media_assets_exist_and_stay_within_web_budgets() -> None:
    mp4 = ROOT / "marketing/site/assets/explainer-16x9.mp4"
    poster = ROOT / "marketing/site/assets/explainer-poster.jpg"
    vtt = ROOT / "marketing/site/assets/explainer.vtt"
    gif = ROOT / "screenshots/explainer-preview.gif"

    for asset in (mp4, poster, vtt, gif):
        assert asset.is_file(), f"Missing video asset: {asset}"
        assert asset.stat().st_size > 0, f"Empty video asset: {asset}"

    assert mp4.stat().st_size <= 6 * 1024 * 1024, "Web explainer MP4 should stay <= 6 MB for fast Pages loads"
    assert gif.stat().st_size <= 4 * 1024 * 1024, "README preview GIF should stay <= 4 MB"
    assert vtt.read_text(encoding="utf-8").startswith("WEBVTT")


def test_video_builder_check_only_validates_narration_wavs(tmp_path: Path, capsys) -> None:
    # Fails honestly when required narration WAVs are missing
    assert build_viral_videos.main(["--repo-root", str(ROOT), "--audio-dir", str(tmp_path), "--mode", "explainer", "--check-only"]) == 1
    err_payload = json.loads(capsys.readouterr().out)
    assert err_payload["ok"] is False
    assert len(err_payload["missing_narration_wavs"]) == 5

    # Succeeds once the mode's required WAV files are present
    for fname in build_viral_videos.required_audio_files("explainer"):
        (tmp_path / fname).write_bytes(b"RIFF")
    assert build_viral_videos.main(["--repo-root", str(ROOT), "--audio-dir", str(tmp_path), "--mode", "explainer", "--check-only"]) == 0
    ok_payload = json.loads(capsys.readouterr().out)
    assert ok_payload["ok"] is True


def test_apify_presets_and_budget_guardrails() -> None:
    for preset in ("tiktok-hooks", "instagram-reels", "youtube-shorts", "gym-leads", "competitor-crawl"):
        spec = apify_viral_intel.build_run_request(preset, max_items=10, max_usd=0.10)
        assert spec["actor_id"]
        assert "maxTotalChargeUsd=0.10" in spec["url"]
        assert "maxItems=10" in spec["url"]

    with pytest.raises(ValueError, match="max_usd"):
        apify_viral_intel.build_run_request("tiktok-hooks", max_items=10, max_usd=1.00)

    with pytest.raises(ValueError, match="max_items"):
        apify_viral_intel.build_run_request("tiktok-hooks", max_items=100, max_usd=0.10)


def test_apify_dry_run_exits_zero_without_token(capsys) -> None:
    rc = apify_viral_intel.main(["tiktok-hooks", "--max-items", "8", "--max-usd", "0.05", "--dry-run"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["dry_run"] is True
    assert payload["actor_id"] == "clockworks~tiktok-scraper"
