import plistlib
from pathlib import Path
from xml.etree import ElementTree


REPO_ROOT = Path(__file__).resolve().parents[2]


def test_android_store_copy_uses_reaction_positioning() -> None:
    full_description = (
        REPO_ROOT / "native-android" / "fastlane" / "metadata" / "android" / "en-US" / "full_description.txt"
    ).read_text(encoding="utf-8")
    short_description = (
        REPO_ROOT / "native-android" / "fastlane" / "metadata" / "android" / "en-US" / "short_description.txt"
    ).read_text(encoding="utf-8").strip()

    assert "TRAIN FOR CHAOS. NOT RHYTHM." in full_description
    assert "random moment" in full_description.lower()
    assert "search terms" not in full_description.lower()  # Google Play treats keyword lists as spam
    assert "reaction" in full_description.lower()
    assert "wrestling" in full_description.lower()
    assert "serious fighters and operators" not in full_description
    assert len(short_description) <= 80
    assert "react" in short_description.lower()
    assert "mma" in short_description.lower()
    assert "timer" in short_description.lower()
    assert "coach voices" not in short_description.lower()
    assert "ai coach" not in short_description.lower()


def test_ios_store_copy_matches_reaction_positioning() -> None:
    description = (
        REPO_ROOT / "native-ios" / "fastlane" / "metadata" / "en-US" / "description.txt"
    ).read_text(encoding="utf-8")
    promotional_text = (
        REPO_ROOT / "native-ios" / "fastlane" / "metadata" / "en-US" / "promotional_text.txt"
    ).read_text(encoding="utf-8").strip()
    subtitle = (
        REPO_ROOT / "native-ios" / "fastlane" / "metadata" / "en-US" / "subtitle.txt"
    ).read_text(encoding="utf-8").strip()
    keywords = (
        REPO_ROOT / "native-ios" / "fastlane" / "metadata" / "en-US" / "keywords.txt"
    ).read_text(encoding="utf-8").strip()

    assert "TRAIN FOR CHAOS. NOT RHYTHM." in description
    assert "trains reaction" in description.lower()
    assert "wrestling" in description.lower()
    assert len(subtitle) <= 30
    assert "timer" not in subtitle.lower()  # Apple already reads it from the name
    assert "boxing" in subtitle.lower()
    assert len(promotional_text) <= 170
    assert "unpredictable" in promotional_text.lower()
    assert "ai coach" not in promotional_text.lower()
    assert len(keywords) <= 100
    keyword_tokens = {k.strip() for k in keywords.split(",")}
    assert "mma" not in keyword_tokens
    assert "boxing" not in keyword_tokens
    assert "hiit" not in keyword_tokens
    assert keyword_tokens.isdisjoint({"random", "timer", "reaction", "drill", "drills"})
    assert "bjj" in keyword_tokens
    assert "wrestling" in keyword_tokens


def test_store_names_carry_the_phrase_people_search_for() -> None:
    ios_name = (REPO_ROOT / "native-ios/fastlane/metadata/en-US/name.txt").read_text(encoding="utf-8").strip()
    android_title = (
        REPO_ROOT / "native-android/fastlane/metadata/android/en-US/title.txt"
    ).read_text(encoding="utf-8").strip()

    for name in (ios_name, android_title):
        assert len(name) <= 30
        assert name.startswith("Random Timer")
        assert name == "Random Timer: Reaction Drills"


def test_ios_store_copy_promises_no_plan_or_price_the_store_does_not_offer() -> None:
    description = (
        REPO_ROOT / "native-ios/fastlane/metadata/en-US/description.txt"
    ).read_text(encoding="utf-8").lower()

    assert "$" not in description
    assert "month" not in description


def test_home_screen_label_is_the_same_whole_name_on_both_phones() -> None:
    plist = plistlib.loads((REPO_ROOT / "native-ios/RandomTimer/Info.plist").read_bytes())
    strings = ElementTree.parse(REPO_ROOT / "native-android/app/src/main/res/values/strings.xml").getroot()
    android_label = strings.find("string[@name='launcher_label']").text

    assert plist["CFBundleDisplayName"] == android_label == "Random Timer"
