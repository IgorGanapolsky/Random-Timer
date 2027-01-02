import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from scripts import generate_ios_store_creatives as creatives


class GenerateIosStoreCreativesTests(unittest.TestCase):
    def _seed_screenshots(self, root: Path, size: tuple[int, int] = (300, 600)) -> Path:
        shots_dir = root / "native-ios" / "fastlane" / "screenshots" / "en-US"
        shots_dir.mkdir(parents=True, exist_ok=True)
        for idx, filename in enumerate(creatives.CREATIVE_COPY.keys(), start=1):
            img = Image.new("RGB", size, (10 * idx, 20 * idx, 30 * idx))
            img.save(shots_dir / filename, format="PNG")
        return shots_dir

    def test_generate_writes_report_and_preserves_dimensions(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            shots_dir = self._seed_screenshots(repo, size=(300, 600))
            original_bytes = (shots_dir / "1_setup.png").read_bytes()

            report = creatives.generate(repo, "en-US")

            report_path = Path(report["report_path"])
            self.assertTrue(report_path.is_file())
            payload = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["locale"], "en-US")
            self.assertEqual(len(payload["written_files"]), len(creatives.CREATIVE_COPY))

            backup_root = shots_dir / "_backup"
            backup_dirs = sorted(backup_root.iterdir())
            self.assertEqual(len(backup_dirs), 1)
            backup_dir = backup_dirs[0]
            self.assertEqual(payload["backup_dir"], str(backup_dir))
            self.assertTrue(backup_dir.is_dir())
            self.assertTrue((backup_dir / "1_setup.png").is_file())

            out = Image.open(shots_dir / "1_setup.png")
            self.assertEqual(out.size, (300, 600))
            self.assertNotEqual(original_bytes, (shots_dir / "1_setup.png").read_bytes())

    def test_generate_uses_the_newest_capture_folder(self):
        with tempfile.TemporaryDirectory() as td:
            shots_dir = self._seed_screenshots(Path(td))
            for stamp in ("20260317_085115", "20261222_220000"):
                folder = shots_dir / "originals" / "_backup" / stamp
                folder.mkdir(parents=True)
                Image.new("RGB", (300, 600)).save(folder / "iphone_setup_raw.png")

            source = creatives._resolve_source_path(
                shots_dir, creatives.CREATIVE_COPY["1_setup.png"].source_candidates
            )

            self.assertEqual(source.parent.name, "20261222_220000")

    def _render(self, name: str, size: tuple[int, int]) -> tuple[Image.Image, Image.Image]:
        """Render a screen with a green top strip and a blue bottom strip."""
        source = Image.new("RGB", size, (128, 128, 128))
        strip = size[1] // 10
        source.paste((0, 255, 0), (0, 0, size[0], strip))
        source.paste((0, 0, 255), (0, size[1] - strip, size[0], size[1]))
        return source, creatives._render_one(source, creatives.CREATIVE_COPY[name])

    def test_whole_app_screen_is_visible(self):
        for name in creatives.CREATIVE_COPY:
            size = (2064, 2752) if "ipad" in name else (1320, 2868)
            with self.subTest(name=name):
                _, out = self._render(name, size)
                column = [out.getpixel((size[0] // 2, y)) for y in range(size[1])]
                green = sum(p == (0, 255, 0) for p in column)
                blue = sum(p == (0, 0, 255) for p in column)
                self.assertGreater(green, 50)
                self.assertAlmostEqual(green, blue, delta=3)

    def test_badge_is_not_covered_by_the_app_screen(self):
        for name in creatives.CREATIVE_COPY:
            size = (2064, 2752) if "ipad" in name else (1320, 2868)
            with self.subTest(name=name):
                _, out = self._render(name, size)
                x = int(size[0] * 0.08) + 18
                rows = [y for y in range(size[1]) if out.getpixel((x, y)) == (220, 38, 38)]
                self.assertTrue(rows)
                self.assertLess(max(rows), int(size[1] * 0.34) - 4)

    def test_generate_fails_when_required_source_is_missing(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            shots_dir = self._seed_screenshots(repo)
            (shots_dir / "7_ipad_stopped.png").unlink()

            with self.assertRaises(FileNotFoundError):
                creatives.generate(repo, "en-US")

    def test_generate_prefers_originals_before_current_files(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            shots_dir = self._seed_screenshots(repo, size=(300, 600))
            originals_dir = shots_dir / "originals"
            originals_dir.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (300, 600), (220, 30, 30)).save(originals_dir / "1_setup.png", format="PNG")

            report = creatives.generate(repo, "en-US")

            assert report["source_files"]["1_setup.png"].endswith("originals/1_setup.png")

    def test_generate_prefers_recovered_raw_iphone_sources_when_available(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            self._seed_screenshots(repo, size=(300, 600))
            raw_dir = repo / "native-ios" / "fastlane" / "screenshots" / "en-US" / "originals" / "_backup" / "20260317_085115"
            raw_dir.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (320, 640), (30, 220, 30)).save(raw_dir / "iphone_setup_raw.png", format="PNG")

            report = creatives.generate(repo, "en-US")

            assert report["source_files"]["1_setup.png"].endswith("iphone_setup_raw.png")


if __name__ == "__main__":
    unittest.main()
