"""The two apps share one design. A redesign of only one platform must fail here."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ANDROID = ROOT / "native-android/app/src/main/java/com/iganapolsky/randomtimer"
IOS_UI = ROOT / "native-ios/RandomTimer/Sources/UI"

SHARED_COLORS = (
    "backgroundDark",
    "timerActive",
    "timerWarning",
    "timerComplete",
    "timerDestructive",
    "textPrimary",
    "textSecondary",
    "textMuted",
    "accentPrimary",
    "accentSecondary",
    "accentText",
)


def _android_colors() -> dict[str, str]:
    source = (ANDROID / "ui/theme/Color.kt").read_text(encoding="utf-8")
    pairs = re.findall(r"val (\w+) = Color\(0xFF([0-9A-Fa-f]{6})\)", source)
    return {name[0].lower() + name[1:]: value.upper() for name, value in pairs}


def _ios_colors() -> dict[str, str]:
    source = (IOS_UI / "Theme/Colors.swift").read_text(encoding="utf-8")
    pairs = re.findall(r'static let (\w+) = Color\(hex: "([0-9A-Fa-f]{6})"\)', source)
    return {name: value.upper() for name, value in pairs}


def test_shared_colors_match() -> None:
    android, ios = _android_colors(), _ios_colors()

    for name in SHARED_COLORS:
        assert android.get(name) == ios[name], name


def test_android_system_bar_icons_stay_light() -> None:
    source = (ANDROID / "MainActivity.kt").read_text(encoding="utf-8")

    assert "statusBarStyle = SystemBarStyle.dark(" in source
    assert "navigationBarStyle = SystemBarStyle.dark(" in source


def _calls(name: str, source: str) -> list[str]:
    """Every `name(...)` call in the source, however deeply its arguments are nested."""
    calls = []
    for match in re.finditer(rf"\b{name}\(", source):
        depth, end = 1, match.end()
        while depth:
            depth += {"(": 1, ")": -1}.get(source[end], 0)
            end += 1
        calls.append(source[match.start() : end])
    return calls


def test_call_search_includes_nested_arguments() -> None:
    call = "Text(modifier = Modifier.clickable(onClick = { open(a(b())) }), color = Red)"

    assert _calls("Text", f"Row {{ {call} }}") == [call]


def test_android_red_text_uses_the_readable_red() -> None:
    """AccentPrimary is for fills and strokes. As text on the dark background it is too dim."""
    for screen in ("ActiveTimerScreen", "PaywallSheet", "TimerSetupScreen"):
        source = (ANDROID / f"ui/screens/{screen}.kt").read_text(encoding="utf-8")
        for call in _calls("Text", source):
            assert "TimerColors.AccentPrimary" not in call, f"{screen}: {call}"


def test_home_offers_the_same_drills() -> None:
    android = re.findall(
        r'\("(\w+)", minSeconds = (\d+), maxSeconds = (\d+), DrillKind\.(\w+)\)',
        (ANDROID / "domain/model/DrillPreset.kt").read_text(encoding="utf-8"),
    )
    ios = re.findall(
        r'name: "(\w+)", minSeconds: (\d+), maxSeconds: (\d+), kind: \.(\w+)\)',
        (IOS_UI.parents[2] / "SharedModels/DrillPresets.swift").read_text(encoding="utf-8"),
    )
    ios = [(*drill, kind.upper()) for *drill, kind in ios]

    assert ios
    assert android == ios


def test_home_has_the_same_sections() -> None:
    android = "".join(
        (ANDROID / path).read_text(encoding="utf-8")
        for path in ("ui/screens/TimerSetupScreen.kt", "ui/components/HomeSections.kt")
    )
    ios = (IOS_UI / "Screens/TimerSetupScreen.swift").read_text(encoding="utf-8")

    for label in (
        "PICK A DRILL",
        "Timer Range",
        "Adjust range",
        "Train like a Pro",
        "Unlock Pro",
        "Settings",
        "Custom Range",
        "Done",
    ):
        assert f'"{label}"' in ios, label
        assert f'"{label}"' in android, label

    for removed_label in ("Fine-tune", "READY · DRILL #1"):
        assert f'"{removed_label}"' not in ios, removed_label
        assert f'"{removed_label}"' not in android, removed_label


def test_timer_screen_offers_the_same_buttons() -> None:
    android = (ANDROID / "ui/screens/ActiveTimerScreen.kt").read_text(encoding="utf-8")
    ios = (IOS_UI / "Screens/ActiveTimerScreen.swift").read_text(encoding="utf-8")

    for kind, label in (
        ("SecondaryButton", "Silence"),
        ("SecondaryButton", "Reset"),
        ("SecondaryButton", "Skip rest"),
        ("DangerButton", "Stop"),
    ):
        android_count = len(re.findall(rf'{kind}\(\s*text = "{label}"', android))
        assert android_count == ios.count(f'{kind}(title: "{label}")'), label
    assert "minHeight = 72.dp" in android
    assert "minHeight: 72" in ios


def test_android_silence_button_is_connected() -> None:
    source = (ANDROID / "ui/navigation/Navigation.kt").read_text(encoding="utf-8")

    assert "onSilence = viewModel::silenceAlarm" in source


def test_ios_red_text_uses_the_readable_red() -> None:
    source = (IOS_UI / "Screens/ActiveTimerScreen.swift").read_text(encoding="utf-8")

    for line in source.splitlines():
        if "foregroundColor(" in line:
            assert ".accentPrimary" not in line, line.strip()


def test_stop_is_as_tall_as_the_button_beside_it() -> None:
    ios = (IOS_UI / "Components/PrimaryButton.swift").read_text(encoding="utf-8")
    android = (ANDROID / "ui/components/PrimaryButton.kt").read_text(encoding="utf-8")

    for name in ("SecondaryButton", "DangerButton"):
        swift = ios.split(f"struct {name}: View")[1].split("var body")[0]
        kotlin = android.split(f"fun {name}(")[1].split("@Composable")[0]
        assert "minHeight: CGFloat = 56" in swift, name
        assert "56.dp" in kotlin, name


def test_timer_ring_uses_the_same_color_for_each_phase() -> None:
    """Designed once, built twice. The running color must also cover the last 30 and 10 seconds."""
    ios = (IOS_UI / "Components/CircularTimerView.swift").read_text(encoding="utf-8")
    android = (ANDROID / "ui/components/CircularTimer.kt").read_text(encoding="utf-8")

    assert "case .running, .warning, .danger: isResting ? .timerWarning : .timerActive" in ios
    assert "case .alarm, .complete: .timerComplete" in ios
    assert re.search(
        r"RUNNING, TimerStatus\.WARNING, TimerStatus\.DANGER ->\s+"
        r"if \(isResting\) TimerColors\.TimerWarning else TimerColors\.TimerActive",
        android,
    )
    assert "TimerStatus.COMPLETE, TimerStatus.ALARM -> TimerColors.TimerComplete" in android


def test_ios_ring_does_not_jump_when_the_alarm_goes_off() -> None:
    screen = (IOS_UI / "Screens/ActiveTimerScreen.swift").read_text(encoding="utf-8")
    status_row = screen.split("private func statusText(")[1].split("private func statusMessage(")[0]
    # A frame around EmptyView takes no room, so the rows below it would move.
    assert "EmptyView()" not in status_row
    assert "Color.clear" in status_row
