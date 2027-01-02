import json
from pathlib import Path

import pytest
from PIL import Image

from scripts import generate_android_store_creatives as creatives


def _write_png(path: Path, size: tuple[int, int], color: tuple[int, int, int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color=color).save(path, format="PNG")


def test_generate_android_store_creatives_writes_expected_outputs(tmp_path: Path) -> None:
    _write_png(tmp_path / "branding" / "app-icon-source.png", (1024, 1024), (20, 30, 40))

    # Pre-populate the screenshots dir with raw source files (the new script reads from phoneScreenshots/)
    screenshots_dir = tmp_path / "native-android/fastlane/metadata/android/en-US/images/phoneScreenshots"
    for filename in creatives.CREATIVE_COPY:
        _write_png(screenshots_dir / filename, (1080, 2340), (40, 70, 100))

    report = creatives.generate(tmp_path)

    assert report["status"] == "success"
    report_path = Path(report["report_path"])
    assert report_path.is_file()
    payload = json.loads(report_path.read_text(encoding="utf-8"))
    assert payload["source_icon"].endswith("branding/app-icon-source.png")

    play_icon = tmp_path / "native-android/fastlane/metadata/android/en-US/images/icon.png"
    assert Image.open(play_icon).size == (1024, 1024)

    for filename in creatives.CREATIVE_COPY:
        assert Image.open(screenshots_dir / filename).size == creatives.PLAY_SCREENSHOT_SIZE

    feature_graphic = (
        tmp_path / "native-android/fastlane/metadata/android/en-US/images/featureGraphic/feature-graphic.png"
    )
    assert Image.open(feature_graphic).size == creatives.FEATURE_GRAPHIC_SIZE


def test_generate_android_store_creatives_fails_without_canonical_icon(tmp_path: Path) -> None:
    screenshots_dir = tmp_path / "native-android/fastlane/metadata/android/en-US/images/phoneScreenshots"
    for filename in creatives.CREATIVE_COPY:
        _write_png(screenshots_dir / filename, (1080, 2340), (12, 34, 56))

    try:
        creatives.generate(tmp_path)
    except FileNotFoundError as exc:
        assert "Canonical icon source missing" in str(exc)
    else:
        raise AssertionError("Expected generate() to fail without canonical icon source")


RED = (255, 0, 0)


def _repo_with_raw_screens(root: Path) -> Path:
    _write_png(root / "branding" / "app-icon-source.png", (1024, 1024), (20, 30, 40))
    raw_dir = root / "raw"
    for filename in creatives.CREATIVE_COPY:
        _write_png(raw_dir / filename, (1080, 2400), RED)
    return raw_dir


def test_raw_screens_are_kept_so_a_second_run_does_not_frame_a_framed_picture(tmp_path: Path) -> None:
    raw_dir = _repo_with_raw_screens(tmp_path)
    shot = tmp_path / "native-android/fastlane/metadata/android/en-US/images/phoneScreenshots/1_setup.png"

    creatives.generate(tmp_path, raw_dir=raw_dir)
    first = shot.read_bytes()
    creatives.generate(tmp_path, raw_dir=raw_dir)

    assert shot.read_bytes() == first
    assert Image.open(raw_dir / "1_setup.png").getpixel((5, 5)) == RED
    assert sorted(p.name for p in shot.parent.iterdir()) == sorted(creatives.CREATIVE_COPY)


def test_the_whole_phone_screen_is_shown(tmp_path: Path) -> None:
    """The Start button is at the bottom of the screen, so the bottom must not be cut off."""
    screen = Image.new("RGB", (1080, 2400), (0, 0, 0))
    screen.paste((255, 0, 0), (0, 0, 1080, 20))
    screen.paste((0, 255, 0), (0, 2380, 1080, 2400))

    framed = creatives._render_play_screenshot(screen, creatives.CREATIVE_COPY["1_setup.png"])

    colors = {color for _, color in framed.getcolors(maxcolors=framed.width * framed.height)}
    assert (255, 0, 0) in colors
    assert (0, 255, 0) in colors


def test_the_existing_play_icon_is_left_alone(tmp_path: Path) -> None:
    """Google Play takes a 512 px icon, and the source is 1024 px."""
    raw_dir = _repo_with_raw_screens(tmp_path)
    icon = tmp_path / "native-android/fastlane/metadata/android/en-US/images/icon.png"
    _write_png(icon, (512, 512), (1, 2, 3))
    before = icon.read_bytes()

    creatives.generate(tmp_path, raw_dir=raw_dir)

    assert icon.read_bytes() == before


def test_nothing_is_written_when_a_raw_screen_is_missing(tmp_path: Path) -> None:
    raw_dir = _repo_with_raw_screens(tmp_path)
    (raw_dir / "4_loop.png").unlink()

    with pytest.raises(FileNotFoundError, match="4_loop.png"):
        creatives.generate(tmp_path, raw_dir=raw_dir)

    assert not list((tmp_path / "native-android").rglob("*.png"))


def test_the_feature_graphic_title_is_not_covered_by_the_phones() -> None:
    screens = [Image.new("RGB", (1080, 2400), RED)] * 3
    graphic = creatives._render_feature_graphic(Image.new("RGB", (1024, 1024)), screens)
    first_phone_x = min(x for x in range(graphic.width) if graphic.getpixel((x, 300)) == RED)

    # The title is the only near-white text. Measure where it was really drawn, without the phones.
    without_phones = creatives._render_feature_graphic(Image.new("RGB", (1024, 1024)), [])
    white = [x for x in range(graphic.width) for y in range(90, 215) if min(without_phones.getpixel((x, y))) > 235]
    assert white
    assert max(white) < first_phone_x
