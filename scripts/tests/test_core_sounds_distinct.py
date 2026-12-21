"""Guard: the 10 core alarm sounds must each be a distinct, approved recording.

The monthly Pro content job once replaced them with placeholder clips, so
"Gong", "Siren" and "Bell" did not sound like their names. Existence and
cross-platform hash checks did not catch it. To change a sound on purpose,
update approved_core_sounds.json in the same PR.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
IOS = ROOT / "native-ios/RandomTimer/Resources/Sounds"
ANDROID = ROOT / "native-android/app/src/main/res/raw"
APPROVED = json.loads((Path(__file__).parent / "approved_core_sounds.json").read_text())
ANDROID_NAME = {"gentle-chime.mp3": "gentle_chime.mp3"}
BITRATES = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _duration_seconds(path: Path) -> float:
    data = path.read_bytes()
    if data[:3] == b"ID3":
        size = ((data[6] & 0x7F) << 21) | ((data[7] & 0x7F) << 14) | ((data[8] & 0x7F) << 7) | (data[9] & 0x7F)
        data = data[10 + size:]
    for i in range(len(data) - 4):
        if data[i] == 0xFF and (data[i + 1] & 0xE0) == 0xE0:
            idx = (data[i + 2] >> 4) & 0xF
            if 0 < idx < 15:
                return len(data) * 8 / (BITRATES[idx] * 1000)
    raise AssertionError(f"{path.name}: no MP3 frame found")


def test_core_sounds_are_distinct_recordings() -> None:
    hashes = {name: _sha(IOS / name) for name in APPROVED}
    assert len(set(hashes.values())) == len(hashes), f"Two core sounds share identical audio: {hashes}"


def test_core_sounds_match_approved_recordings_on_both_platforms() -> None:
    for name, expected in APPROVED.items():
        assert _sha(IOS / name) == expected, f"iOS {name} changed from the approved recording"
        android = ANDROID / ANDROID_NAME.get(name, name)
        assert _sha(android) == expected, f"Android {android.name} changed from the approved recording"


def test_core_sounds_have_plausible_duration() -> None:
    for name in APPROVED:
        seconds = _duration_seconds(IOS / name)
        assert 1.0 <= seconds <= 30.0, f"{name} duration {seconds:.2f}s outside 1-30s"
