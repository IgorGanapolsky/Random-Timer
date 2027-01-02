#!/usr/bin/env python3
"""Deterministic studio video renderer for Random Tactical Timer.

Builds:
  1. 16:9 Product Explainer (1920x1080 YouTube/Google Vids master + 1280x720 web MP4
     + poster JPG + synchronized WebVTT captions + lightweight README preview GIF)
  2. Three 9:16 Vertical Viral Shorts/Reels/TikTok masters (1080x1920, 30fps,
     platform safe-zone kinetic word-highlighted captions, real app UI, real alarms
     and Pro voice callouts, and studio TTS narration).

Uses only Python Pillow + local FFmpeg ($0 rendering cost) and real shipped repo assets.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFilter, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[1]
FFMPEG_BIN = (
    shutil.which("ffmpeg")
    or (str(Path.home() / ".local/bin/ffmpeg") if (Path.home() / ".local/bin/ffmpeg").exists() else "ffmpeg")
)

# Brand palette (matches marketing/site/home.css & native OLED dark theme)
BG_HEX = (9, 9, 14)
PANEL_HEX = (24, 24, 31)
LINE_HEX = (58, 58, 70)
TEXT_HEX = (246, 246, 249)
MUTED_HEX = (176, 176, 190)
CRIMSON = (220, 38, 38)
CRIMSON_BRIGHT = (248, 72, 72)
AMBER = (245, 158, 11)
EMERALD = (16, 185, 129)

FONT_BOLD_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Impact.ttf",
    "/System/Library/Fonts/HelveticaNeue.ttc",
    "/System/Library/Fonts/SFNS.ttf",
]
FONT_SANS_CANDIDATES = [
    "/System/Library/Fonts/SFNS.ttf",
    "/System/Library/Fonts/HelveticaNeue.ttc",
    "/System/Library/Fonts/Helvetica.ttc",
]
FONT_MONO_CANDIDATES = [
    "/System/Library/Fonts/SFNSMono.ttf",
    "/System/Library/Fonts/SFNS.ttf",
]


@dataclass(frozen=True)
class CaptionCue:
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class AudioTrackEvent:
    path: Path
    start_sec: float
    gain_db: float = 0.0
    max_duration: Optional[float] = None


def _pick_font(candidates: Sequence[str], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for p in candidates:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def probe_duration(media_path: Path) -> float:
    proc = subprocess.run(
        [FFMPEG_BIN, "-i", str(media_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    for line in proc.stderr.splitlines():
        if "Duration:" in line:
            part = line.split("Duration:", 1)[1].split(",", 1)[0].strip()
            h, m, s = part.split(":")
            return int(h) * 3600 + int(m) * 60 + float(s)
    raise RuntimeError(f"Could not determine duration for {media_path}")


def ease_out_cubic(x: float) -> float:
    t = max(0.0, min(1.0, x))
    return 1.0 - (1.0 - t) ** 3


def ease_in_out(x: float) -> float:
    t = max(0.0, min(1.0, x))
    return t * t * (3.0 - 2.0 * t)


def load_ui_assets(repo_root: Path) -> Dict[str, Image.Image]:
    """Load real modern Obsidian+Crimson UI screenshots and clean obsolete helper lines."""
    setup = Image.open(repo_root / "marketing/site/assets/app-setup.webp").convert("RGBA")
    # Cleanly mask obsolete "Quick start: the default drill fires in 5-30 seconds." line
    # right above the red CTA button so videos reflect the current uncluttered setup UI.
    draw = ImageDraw.Draw(setup)
    sw, sh = setup.size
    draw.rectangle((0, int(sh * 0.855), sw, int(sh * 0.888)), fill=(10, 10, 14, 255))

    running = Image.open(repo_root / "marketing/site/assets/app-running.webp").convert("RGBA")

    # Crop crisp raw Settings/Voice UI inside the iOS store slide (3_alarm.png: 1320x2868)
    slide3 = Image.open(repo_root / "native-ios/fastlane/screenshots/en-US/3_alarm.png").convert("RGBA")
    w3, h3 = slide3.size
    # Phone inner screen sits cleanly inside x=[19%, 81%], y=[35.5%, 95.5%]
    settings_crop = slide3.crop((int(w3 * 0.195), int(h3 * 0.355), int(w3 * 0.805), int(h3 * 0.955)))

    # Crop Android Voice/Settings screen cleanly from 3_voice.png (1080x2400)
    android3 = Image.open(
        repo_root / "native-android/fastlane/metadata/android/en-US/images/phoneScreenshots/3_voice.png"
    ).convert("RGBA")
    aw, ah = android3.size
    android_crop = android3.crop((int(aw * 0.195), int(ah * 0.355), int(aw * 0.805), int(ah * 0.955)))

    icon = Image.open(
        repo_root / "native-ios/RandomTimer/Resources/Assets.xcassets/AppIcon.appiconset/icon-1024.png"
    ).convert("RGBA")

    return {
        "setup": setup,
        "running": running,
        "settings": settings_crop,
        "android": android_crop,
        "icon": icon,
    }


def make_base_canvas(width: int, height: int, glow_strength: float = 0.28, glow_center: Tuple[float, float] = (0.72, 0.48)) -> Image.Image:
    """Create sleek obsidian dark tactical backdrop with subtle grid and crimson radial glow."""
    img = Image.new("RGBA", (width, height), BG_HEX + (255,))
    # Radial crimson aura
    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    cx, cy = int(width * glow_center[0]), int(height * glow_center[1])
    max_r = int(max(width, height) * 0.55)
    steps = 16
    for i in range(steps, 0, -1):
        frac = i / steps
        r = int(max_r * frac)
        alpha = int(255 * glow_strength * ((1.0 - frac) ** 1.7) * 0.45)
        if alpha > 0:
            gd.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(220, 38, 38, alpha))
    img = Image.alpha_composite(img, glow)

    # Subtle tactical grid
    grid = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(grid)
    step = max(48, width // 22)
    for x in range(0, width, step):
        gdraw.line((x, 0, x, height), fill=(255, 255, 255, 10), width=1)
    for y in range(0, height, step):
        gdraw.line((0, y, width, y), fill=(255, 255, 255, 10), width=1)
    return Image.alpha_composite(img, grid)


def make_phone_mockup(screen: Image.Image, target_h: int, glow_color: Optional[Tuple[int, int, int]] = None, glow_alpha: int = 0) -> Image.Image:
    """Render a titanium-bezel OLED phone mockup around a real UI screenshot."""
    aspect = screen.width / screen.height
    inner_h = target_h - 24
    inner_w = int(inner_h * aspect)
    bezel = 12
    pad = 44
    canvas = Image.new("RGBA", (inner_w + bezel * 2 + pad * 2, inner_h + bezel * 2 + pad * 2), (0, 0, 0, 0))

    # Drop shadow / impact glow
    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(shadow)
    box = (pad, pad, pad + inner_w + bezel * 2, pad + inner_h + bezel * 2)
    if glow_color and glow_alpha > 0:
        sdraw.rounded_rectangle(
            (box[0] - 10, box[1] - 10, box[2] + 10, box[3] + 10),
            radius=48,
            fill=glow_color + (min(220, glow_alpha),),
        )
        shadow = shadow.filter(ImageFilter.GaussianBlur(22))
    else:
        sdraw.rounded_rectangle(
            (box[0] + 6, box[1] + 14, box[2] + 6, box[3] + 18),
            radius=42,
            fill=(0, 0, 0, 170),
        )
        shadow = shadow.filter(ImageFilter.GaussianBlur(18))
    canvas = Image.alpha_composite(canvas, shadow)

    # Titanium outer chassis
    body = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    bdraw = ImageDraw.Draw(body)
    bdraw.rounded_rectangle(box, radius=42, fill=(18, 18, 24, 255), outline=(92, 92, 108, 255), width=3)

    # Rounded screen mask
    resized = screen.resize((inner_w, inner_h), Image.Resampling.LANCZOS)
    mask = Image.new("L", (inner_w, inner_h), 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.rounded_rectangle((0, 0, inner_w, inner_h), radius=32, fill=255)
    body.paste(resized, (pad + bezel, pad + bezel), mask)
    return Image.alpha_composite(canvas, body)


def make_watch_mockup(width_px: int, pulse: float, alarm_flash: float = 0.0) -> Image.Image:
    """Render sleek Apple Watch Ultra/Series frame showing live standalone wrist haptics."""
    w = width_px
    h = int(width_px * 1.22)
    pad = 24
    img = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # Strap top & bottom
    strap_w = int(w * 0.56)
    sx0 = pad + (w - strap_w) // 2
    d.rounded_rectangle((sx0, 0, sx0 + strap_w, pad + 18), radius=10, fill=(38, 38, 46, 255))
    d.rounded_rectangle((sx0, pad + h - 18, sx0 + strap_w, pad * 2 + h), radius=10, fill=(38, 38, 46, 255))
    # Digital Crown
    d.rounded_rectangle((pad + w - 2, pad + int(h * 0.24), pad + w + 12, pad + int(h * 0.44)), radius=5, fill=(120, 120, 134, 255))
    # Titanium watch case
    d.rounded_rectangle((pad, pad, pad + w, pad + h), radius=42, fill=(22, 22, 28, 255), outline=(112, 112, 126, 255), width=4)
    # Inner OLED screen
    in_pad = 12
    screen_box = (pad + in_pad, pad + in_pad, pad + w - in_pad, pad + h - in_pad)
    bg = (int(12 + 170 * alarm_flash), int(12 + 18 * alarm_flash), int(16 + 18 * alarm_flash), 255)
    d.rounded_rectangle(screen_box, radius=32, fill=bg)
    # Animated tactical ring
    cx = pad + w // 2
    cy = pad + int(h * 0.46)
    r = int(w * 0.29)
    ring_col = CRIMSON_BRIGHT if alarm_flash > 0.2 else CRIMSON
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(65, 65, 76, 255), width=10)
    span = int(60 + 250 * (0.5 + 0.5 * math.sin(pulse * 3.0)))
    d.arc((cx - r, cy - r, cx + r, cy + r), start=-90, end=-90 + span, fill=ring_col + (255,), width=10)

    f_title = _pick_font(FONT_SANS_CANDIDATES, max(16, w // 11))
    f_big = _pick_font(FONT_BOLD_CANDIDATES, max(24, w // 6))
    f_sub = _pick_font(FONT_MONO_CANDIDATES, max(14, w // 13))
    label = "GO! REACT" if alarm_flash > 0.25 else "5s - 30s"
    d.text((cx, pad + 24), "APPLE WATCH", font=f_title, fill=MUTED_HEX, anchor="mt")
    d.text((cx, cy), label, font=f_big, fill=TEXT_HEX, anchor="mm")
    d.text((cx, pad + h - 32), "WRIST HAPTICS", font=f_sub, fill=CRIMSON_BRIGHT if alarm_flash <= 0.2 else TEXT_HEX, anchor="mb")
    return img


def draw_pill(draw: ImageDraw.ImageDraw, xy: Tuple[int, int], text: str, font, bg=CRIMSON, fg=TEXT_HEX, pad_x: int = 22, pad_y: int = 10, anchor: str = "lt") -> Tuple[int, int, int, int]:
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    bw, bh = tw + pad_x * 2, th + pad_y * 2
    x, y = xy
    if anchor == "mt":
        x -= bw // 2
    elif anchor == "mm":
        x -= bw // 2
        y -= bh // 2
    draw.rounded_rectangle((x, y, x + bw, y + bh), radius=bh // 2, fill=bg)
    draw.text((x + pad_x, y + pad_y - bbox[1]), text, font=font, fill=fg)
    return (x, y, x + bw, y + bh)


def draw_wrapped_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font,
    max_width: int,
    origin: Tuple[int, int],
    fill=TEXT_HEX,
    line_gap: int = 12,
    align: str = "left",
) -> int:
    words = text.split()
    lines: List[str] = []
    cur: List[str] = []
    for w in words:
        trial = " ".join(cur + [w])
        bb = draw.textbbox((0, 0), trial, font=font)
        if bb[2] - bb[0] <= max_width or not cur:
            cur.append(w)
        else:
            lines.append(" ".join(cur))
            cur = [w]
    if cur:
        lines.append(" ".join(cur))

    y = origin[1]
    for line in lines:
        bb = draw.textbbox((0, 0), line, font=font)
        lw, lh = bb[2] - bb[0], bb[3] - bb[1]
        if align == "center":
            lx = origin[0] - lw // 2
        else:
            lx = origin[0]
        draw.text((lx, y - bb[1]), line, font=font, fill=fill)
        y += lh + line_gap
    return y


def draw_kinetic_caption(
    img: Image.Image,
    text: str,
    progress: float,
    center_x: int,
    center_y: int,
    max_width: int,
    font_size: int = 62,
) -> Image.Image:
    """Draw high-contrast Hormozi/tactical word-highlighted caption inside platform safe zone."""
    words = text.upper().split()
    if not words:
        return img
    active_idx = min(len(words) - 1, max(0, int(progress * len(words))))
    # Show sliding 4-word window for fast mobile readability
    win = 4
    start_w = max(0, min(len(words) - win, (active_idx // win) * win))
    chunk = words[start_w : start_w + win]
    local_active = active_idx - start_w

    font = _pick_font(FONT_BOLD_CANDIDATES, font_size)
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)

    # Measure chunk in 1 or 2 lines
    lines: List[List[Tuple[str, bool]]] = []
    cur: List[Tuple[str, bool]] = []
    cur_w = 0
    space_w = d.textbbox((0, 0), " ", font=font)[2]
    for i, w in enumerate(chunk):
        ww = d.textbbox((0, 0), w, font=font)[2]
        if cur and cur_w + space_w + ww > max_width:
            lines.append(cur)
            cur = [(w, i == local_active)]
            cur_w = ww
        else:
            cur.append((w, i == local_active))
            cur_w += (space_w if cur_w else 0) + ww
    if cur:
        lines.append(cur)

    line_h = int(font_size * 1.24)
    total_h = len(lines) * line_h
    pill_w = min(max_width + 48, img.width - 120)
    top_y = center_y - total_h // 2
    d.rounded_rectangle(
        (center_x - pill_w // 2, top_y - 20, center_x + pill_w // 2, top_y + total_h + 20),
        radius=24,
        fill=(8, 8, 12, 205),
        outline=(220, 38, 38, 180),
        width=2,
    )

    y = top_y
    for line in lines:
        widths = [d.textbbox((0, 0), w, font=font)[2] for w, _ in line]
        row_w = sum(widths) + space_w * (len(line) - 1)
        x = center_x - row_w // 2
        for (word, is_act), ww in zip(line, widths):
            color = AMBER if is_act else TEXT_HEX
            if is_act:
                d.rounded_rectangle((x - 10, y - 4, x + ww + 10, y + font_size + 8), radius=12, fill=(220, 38, 38, 225))
                color = TEXT_HEX
            d.text((x + 2, y + 3), word, font=font, fill=(0, 0, 0, 220))
            d.text((x, y), word, font=font, fill=color)
            x += ww + space_w
        y += line_h
    return Image.alpha_composite(img, overlay)


def build_audio_mix(
    events: Sequence[AudioTrackEvent],
    total_duration: float,
    out_wav: Path,
    include_heartbeat: bool = True,
) -> None:
    """Mix voiceovers, authentic app alarms/callouts, and dark tactical pulse in FFmpeg."""
    cmd: List[str] = [FFMPEG_BIN, "-y"]
    filter_parts: List[str] = []
    mix_labels: List[str] = []

    # Input 0: subtle dark tactical pulse bed (zero-cost synthesized sub-bass heartbeat)
    if include_heartbeat:
        cmd.extend(["-f", "lavfi", "-t", f"{total_duration:.3f}", "-i", "anullsrc=r=48000:cl=stereo"])
        cmd.extend(
            [
                "-f",
                "lavfi",
                "-t",
                f"{total_duration:.3f}",
                "-i",
                "aevalsrc='0.045*sin(2*PI*58*t)*pow(max(0,sin(PI*1.35*t)),10)+0.025*sin(2*PI*116*t)*pow(max(0,sin(PI*1.35*t)),14)':s=48000:c=stereo",
            ]
        )
        filter_parts.append("[1:a]lowpass=f=240,volume=-4dB[bed]")
        mix_labels.append("[bed]")
        input_offset = 2
    else:
        cmd.extend(["-f", "lavfi", "-t", f"{total_duration:.3f}", "-i", "anullsrc=r=48000:cl=stereo"])
        mix_labels.append("[0:a]")
        input_offset = 1

    for idx, ev in enumerate(events):
        in_idx = input_offset + idx
        cmd.extend(["-i", str(ev.path)])
        delay_ms = int(round(ev.start_sec * 1000))
        chain = [f"aresample=48000", "aformat=channel_layouts=stereo"]
        if ev.max_duration is not None:
            chain.append(f"atrim=0:{ev.max_duration:.3f}")
            chain.append(f"afade=t=out:st={max(0.0, ev.max_duration - 0.18):.3f}:d=0.18")
        if abs(ev.gain_db) > 0.01:
            chain.append(f"volume={ev.gain_db:.1f}dB")
        chain.append(f"adelay={delay_ms}|{delay_ms}")
        label = f"[a{idx}]"
        filter_parts.append(f"[{in_idx}:a]" + ",".join(chain) + label)
        mix_labels.append(label)

    amix_in = "".join(mix_labels)
    filter_parts.append(
        f"{amix_in}amix=inputs={len(mix_labels)}:duration=first:dropout_transition=0:normalize=0,"
        f"alimiter=limit=0.92:level=disabled,atrim=0:{total_duration:.3f}[outa]"
    )
    cmd.extend(["-filter_complex", ";".join(filter_parts), "-map", "[outa]", "-c:a", "pcm_s16le", str(out_wav)])
    subprocess.run(cmd, check=True, capture_output=True)


def pipe_frames_to_mp4(
    width: int,
    height: int,
    fps: int,
    total_duration: float,
    audio_wav: Path,
    out_mp4: Path,
    frame_fn,
    crf: int = 20,
    poster_out: Optional[Path] = None,
    poster_sec: float = 1.5,
) -> None:
    """Stream raw RGB frames into FFmpeg H.264/AAC MP4 with faststart moov atom."""
    total_frames = int(round(total_duration * fps))
    poster_frame = int(round(poster_sec * fps))
    cmd = [
        FFMPEG_BIN,
        "-y",
        "-f",
        "rawvideo",
        "-vcodec",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{width}x{height}",
        "-r",
        str(fps),
        "-i",
        "-",
        "-i",
        str(audio_wav),
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        str(crf),
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-movflags",
        "+faststart",
        "-shortest",
        str(out_mp4),
    ]
    with tempfile.NamedTemporaryFile(prefix="rt-ffmpeg-", suffix=".log", delete=False) as err_f:
        err_path = Path(err_f.name)
    try:
        with open(err_path, "wb") as err_out:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err_out)
            assert proc.stdin is not None
            for i in range(total_frames):
                t = i / fps
                im = frame_fn(t).convert("RGB")
                if poster_out is not None and i == poster_frame:
                    im.save(poster_out, format="JPEG", quality=92)
                proc.stdin.write(im.tobytes())
            proc.stdin.close()
            rc = proc.wait()
        if rc != 0:
            stderr = err_path.read_text(encoding="utf-8", errors="replace")
            raise RuntimeError(f"FFmpeg encode failed ({rc}): {stderr[-1200:]}")
    finally:
        err_path.unlink(missing_ok=True)


def format_vtt_ts(sec: float) -> str:
    ms = int(round(sec * 1000))
    h, rem = divmod(ms, 3600_000)
    m, rem = divmod(rem, 60_000)
    s, ms_rem = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}.{ms_rem:03d}"


def write_webvtt(cues: Sequence[CaptionCue], out_path: Path) -> None:
    lines = ["WEBVTT", ""]
    for cue in cues:
        lines.append(f"{format_vtt_ts(cue.start)} --> {format_vtt_ts(cue.end)}")
        lines.append(cue.text)
        lines.append("")
    out_path.write_text("\n".join(lines), encoding="utf-8")


def render_explainer_16x9(
    repo_root: Path,
    audio_dir: Path,
    master_out: Path,
    web_out: Path,
    poster_out: Path,
    vtt_out: Path,
    gif_out: Path,
    assets: Dict[str, Image.Image],
) -> Dict[str, object]:
    """Render 16:9 Product Explainer (1920x1080 master + 1280x720 web + poster + VTT + README GIF)."""
    W, H, FPS = 1920, 1080, 30
    sounds = repo_root / "native-ios/RandomTimer/Resources/Sounds"
    callouts = repo_root / "native-ios/RandomTimer/Resources/Audio"

    d1 = probe_duration(audio_dir / "exp_s1.wav")
    d2 = probe_duration(audio_dir / "exp_s2.wav")
    d3 = probe_duration(audio_dir / "exp_s3.wav")
    d4 = probe_duration(audio_dir / "exp_s4.wav")
    d5 = probe_duration(audio_dir / "exp_s5.wav")

    # Timeline layout (seconds)
    s1_start = 0.20
    s1_end = s1_start + d1 + 0.35
    s2_start = s1_end
    s2_end = s2_start + d2 + 0.40
    s3_start = s2_end
    buzzer_at = s3_start + d3 + 0.15
    callout_at = buzzer_at + 1.05
    s3_end = callout_at + 2.45
    s4_start = s3_end
    s4_end = s4_start + d4 + 0.45
    s5_start = s4_end
    total_dur = s5_start + d5 + 0.90

    events = [
        AudioTrackEvent(audio_dir / "exp_s1.wav", s1_start, gain_db=1.5),
        AudioTrackEvent(audio_dir / "exp_s2.wav", s2_start, gain_db=1.5),
        AudioTrackEvent(audio_dir / "exp_s3.wav", s3_start, gain_db=1.5),
        AudioTrackEvent(sounds / "buzzer.mp3", buzzer_at, gain_db=-4.5, max_duration=1.15),
        AudioTrackEvent(callouts / "cmd_instant_response_go.mp3", callout_at, gain_db=1.0),
        AudioTrackEvent(audio_dir / "exp_s4.wav", s4_start, gain_db=1.5),
        AudioTrackEvent(audio_dir / "exp_s5.wav", s5_start, gain_db=1.5),
    ]
    cues = [
        CaptionCue(s1_start, s1_end, "Fixed round timers train rhythm. Real fights don't."),
        CaptionCue(s2_start, s2_end, "Pick a random window (5s–30s) or tap a built-in boxing, MMA, BJJ, or HIIT drill."),
        CaptionCue(s3_start, buzzer_at, "The countdown stays hidden. You don't know when it fires... until you explode."),
        CaptionCue(buzzer_at, s3_end, "[TACTICAL BUZZER] Instant response, go!"),
        CaptionCue(s4_start, s4_end, "Works on your lock screen, Apple Watch, and Android. Zero ads. Free to start."),
        CaptionCue(s5_start, total_dur, "Random Tactical Timer. Train reaction, not rhythm. Free on iOS and Android."),
    ]
    write_webvtt(cues, vtt_out)

    # Pre-build crisp phone mockups
    phone_setup = make_phone_mockup(assets["setup"], 820)
    phone_running = make_phone_mockup(assets["running"], 820)
    phone_running_glow = make_phone_mockup(assets["running"], 820, glow_color=CRIMSON_BRIGHT, glow_alpha=210)
    phone_settings = make_phone_mockup(assets["settings"], 740)
    phone_android = make_phone_mockup(assets["android"], 700)
    icon_big = assets["icon"].resize((168, 168), Image.Resampling.LANCZOS)
    icon_mask = Image.new("L", (168, 168), 0)
    ImageDraw.Draw(icon_mask).rounded_rectangle((0, 0, 168, 168), radius=36, fill=255)

    base_normal = make_base_canvas(W, H, glow_strength=0.34, glow_center=(0.74, 0.48))
    base_center = make_base_canvas(W, H, glow_strength=0.40, glow_center=(0.50, 0.46))
    base_scene3 = make_base_canvas(W, H, glow_strength=0.36, glow_center=(0.68, 0.50))
    base_scene3_hot = make_base_canvas(W, H, glow_strength=0.82, glow_center=(0.68, 0.50))
    base_scene4 = make_base_canvas(W, H, glow_strength=0.34, glow_center=(0.64, 0.52))

    f_badge = _pick_font(FONT_SANS_CANDIDATES, 26)
    f_h1 = _pick_font(FONT_BOLD_CANDIDATES, 96)
    f_h2 = _pick_font(FONT_BOLD_CANDIDATES, 76)
    f_sub = _pick_font(FONT_SANS_CANDIDATES, 36)
    f_mono = _pick_font(FONT_MONO_CANDIDATES, 34)
    f_mono_xl = _pick_font(FONT_MONO_CANDIDATES, 128)
    f_small = _pick_font(FONT_SANS_CANDIDATES, 26)

    def draw_frame(t: float) -> Image.Image:
        # Progress bar along very top
        if t < s1_end:
            # SCENE 1: Hook — Fixed timers train rhythm. Real fights don't.
            p = ease_out_cubic(t / 0.7)
            img = base_center.copy()
            d = ImageDraw.Draw(img)
            draw_pill(d, (W // 2, 118), "RANDOM TACTICAL TIMER", f_badge, bg=CRIMSON, anchor="mt")
            # Animated clock snapping from fixed "03:00" to chaotic "??:??"
            snap = t > 1.75
            clock_text = "?? : ??" if snap else f"00:{int(max(0, 18 - t * 9)):02d}"
            clock_col = CRIMSON_BRIGHT if snap else (110, 110, 128)
            cy = 340
            r = 165
            d.ellipse((W // 2 - r, cy - r, W // 2 + r, cy + r), outline=(55, 55, 68, 255), width=12)
            arc_end = -90 + int(((t * 140) % 360) if snap else 240)
            d.arc((W // 2 - r, cy - r, W // 2 + r, cy + r), start=-90, end=arc_end, fill=clock_col + (255,), width=12)
            d.text((W // 2, cy), clock_text, font=f_mono_xl, fill=TEXT_HEX if snap else MUTED_HEX, anchor="mm")

            y_off = int((1.0 - p) * 35)
            d.text((W // 2, 600 + y_off), "FIXED TIMERS TRAIN RHYTHM.", font=f_h1, fill=MUTED_HEX if snap else TEXT_HEX, anchor="mt")
            if t > 1.65:
                p2 = ease_out_cubic((t - 1.65) / 0.45)
                d.text((W // 2, 725 + int((1.0 - p2) * 28)), "REAL FIGHTS DON'T.", font=f_h1, fill=CRIMSON_BRIGHT, anchor="mt")
            d.text((W // 2, 875), "BOXING  •  MMA  •  BJJ  •  MUAY THAI  •  HIIT", font=f_mono, fill=MUTED_HEX, anchor="mt")

        elif t < s2_end:
            # SCENE 2: Real Setup Screen Showcase
            lt = t - s2_start
            p = ease_out_cubic(lt / 0.65)
            img = base_normal.copy()
            d = ImageDraw.Draw(img)
            draw_pill(d, (110, 130), "STEP 1 • SET YOUR CHAOS WINDOW", f_badge, bg=CRIMSON)
            draw_wrapped_text(d, "PICK A RANGE.\nTAP A DRILL.", f_h1, 860, (110, 215), fill=TEXT_HEX, line_gap=16)
            bullets = [
                ("5s – 30s Random Window", "Custom ranges up to 5 min free (60 min Pro)"),
                ("5 Ready-Made Combat Drills", "Shadow, Sparring, Rounds, Circuits & Reaction"),
                ("Zero Ads. Zero Account.", "Open the app and hit Start in 2 seconds"),
            ]
            by = 495
            for idx, (head, desc) in enumerate(bullets):
                appear = ease_out_cubic((lt - 0.35 - idx * 0.85) / 0.45)
                if appear <= 0.01:
                    continue
                bx = int(110 - (1.0 - appear) * 40)
                d.rounded_rectangle((bx, by, bx + 840, by + 116), radius=20, fill=PANEL_HEX + (245,), outline=CRIMSON if idx == 0 else LINE_HEX, width=2)
                d.text((bx + 28, by + 20), head, font=_pick_font(FONT_SANS_CANDIDATES, 34), fill=TEXT_HEX)
                d.text((bx + 28, by + 66), desc, font=f_small, fill=MUTED_HEX)
                by += 136

            px = int(1185 + (1.0 - p) * 140)
            py = int(85 + math.sin(lt * 1.4) * 8)
            img.alpha_composite(phone_setup, (px, py))

        elif t < s3_end:
            # SCENE 3: Hidden Countdown -> SUDDEN REAL BUZZER + PRO VOICE CALLOUT!
            lt = t - s3_start
            fired = t >= buzzer_at
            flash = max(0.0, 1.0 - (t - buzzer_at) / 0.65) if fired else 0.0
            img = Image.blend(base_scene3, base_scene3_hot, flash) if flash > 0.01 else base_scene3.copy()
            d = ImageDraw.Draw(img)
            if fired:
                draw_pill(d, (110, 130), "CUE FIRED • REACT NOW!", f_badge, bg=CRIMSON_BRIGHT)
                draw_wrapped_text(d, "INSTANT RESPONSE.\nGO!", f_h1, 860, (110, 220), fill=CRIMSON_BRIGHT, line_gap=18)
                d.rounded_rectangle((110, 500, 930, 720), radius=24, fill=(38, 14, 18, 245), outline=CRIMSON_BRIGHT, width=3)
                d.text((146, 535), "REAL IN-APP BUZZER + AI VOICE CUE", font=f_mono, fill=AMBER)
                d.text((146, 595), "“Instant response, go!”", font=_pick_font(FONT_BOLD_CANDIDATES, 62), fill=TEXT_HEX)
                # Animated audio waveform bars
                for b in range(28):
                    bh = int(14 + 44 * abs(math.sin((t - buzzer_at) * 16.0 + b * 0.65)))
                    bx = 148 + b * 26
                    d.rounded_rectangle((bx, 780 - bh // 2, bx + 14, 780 + bh // 2), radius=6, fill=CRIMSON_BRIGHT)
            else:
                draw_pill(d, (110, 130), "STEP 2 • ZERO COUNTDOWN TO CHEAT", f_badge, bg=(42, 42, 54))
                draw_wrapped_text(d, "STAY LOOSE.\nWAIT FOR THE CUE.", f_h1, 860, (110, 220), fill=TEXT_HEX, line_gap=18)
                # Tension progress bar (deliberately erratic / unknown!)
                d.text((110, 520), "WINDOW: 5s – 30s   |   REMAINING: HIDDEN", font=f_mono, fill=MUTED_HEX)
                d.rounded_rectangle((110, 585, 920, 625), radius=20, fill=PANEL_HEX, outline=LINE_HEX, width=2)
                pulse_x = 120 + int((0.5 + 0.5 * math.sin(lt * 2.4)) * 620)
                d.rounded_rectangle((pulse_x, 593, pulse_x + 170, 617), radius=12, fill=CRIMSON)
                d.text((110, 675), "No fixed bell to anticipate. Pure reaction under pressure.", font=f_sub, fill=MUTED_HEX)

            pm = phone_running_glow if fired else phone_running
            shake_x = int(math.sin((t - buzzer_at) * 65) * 14 * flash) if fired else 0
            img.alpha_composite(pm, (1175 + shake_x, 85))

        elif t < s4_end:
            # SCENE 4: iPhone + Apple Watch + Android Ecosystem
            lt = t - s4_start
            p = ease_out_cubic(lt / 0.6)
            img = base_scene4.copy()
            d = ImageDraw.Draw(img)
            draw_pill(d, (96, 110), "BUILT FOR REAL GYMS", f_badge, bg=CRIMSON)
            draw_wrapped_text(d, "IPHONE.\nAPPLE WATCH.\nANDROID.", f_h2, 760, (96, 185), fill=TEXT_HEX, line_gap=14)
            cards = [
                "Lock-Screen Live Activities (screen-off safe)",
                "Standalone Apple Watch wrist haptics",
                "Male & female Pro voice callouts + 10+ alarms",
                "Zero Ads — Free forever or optional Pro",
            ]
            cy = 515
            for idx, line in enumerate(cards):
                ap = ease_out_cubic((lt - 0.25 - idx * 0.45) / 0.4)
                if ap <= 0.01:
                    continue
                d.rounded_rectangle((96, cy, 800, cy + 88), radius=16, fill=PANEL_HEX + (240,), outline=LINE_HEX, width=2)
                d.ellipse((122, cy + 32, 146, cy + 56), fill=EMERALD)
                d.text((166, cy + 26), line, font=_pick_font(FONT_SANS_CANDIDATES, 28), fill=TEXT_HEX)
                cy += 106

            # Composite iOS Voice Settings + Android + Apple Watch cleanly
            img.alpha_composite(phone_android, (1330, int(185 + (1.0 - p) * 90)))
            img.alpha_composite(phone_settings, (895, int(115 + (1.0 - p) * 60)))
            watch = make_watch_mockup(265, lt, alarm_flash=max(0.0, math.sin(lt * 3.0) - 0.5))
            img.alpha_composite(watch, (1185, int(520 + (1.0 - p) * 110)))

        else:
            # SCENE 5: High-Conversion CTA End Card
            lt = t - s5_start
            p = ease_out_cubic(lt / 0.55)
            img = base_center.copy()
            d = ImageDraw.Draw(img)
            img.paste(icon_big, (W // 2 - 84, int(125 + (1.0 - p) * 24)), icon_mask)
            d.text((W // 2, 335), "RANDOM TACTICAL TIMER", font=f_h1, fill=TEXT_HEX, anchor="mt")
            d.text((W // 2, 460), "Train reaction, not rhythm.", font=_pick_font(FONT_SANS_CANDIDATES, 48), fill=CRIMSON_BRIGHT, anchor="mt")
            # Store CTA buttons
            draw_pill(d, (W // 2 - 260, 595), "FREE ON APP STORE (iOS + WATCH)", _pick_font(FONT_SANS_CANDIDATES, 28), bg=CRIMSON, pad_x=34, pad_y=20, anchor="mm")
            draw_pill(d, (W // 2 + 275, 595), "FREE ON GOOGLE PLAY (ANDROID)", _pick_font(FONT_SANS_CANDIDATES, 28), bg=PANEL_HEX, pad_x=34, pad_y=20, anchor="mm")
            d.text((W // 2, 705), "No account required  •  Zero ads  •  Optional one-time or annual Pro", font=f_sub, fill=MUTED_HEX, anchor="mt")
            d.text((W // 2, 785), "igorganapolsky.github.io/Random-Timer", font=f_mono, fill=TEXT_HEX, anchor="mt")

        # Sleek crimson progress bar at bottom edge
        d = ImageDraw.Draw(img)
        prog_w = int(W * min(1.0, t / total_dur))
        d.rectangle((0, H - 8, W, H), fill=(26, 26, 34, 255))
        d.rectangle((0, H - 8, prog_w, H), fill=CRIMSON_BRIGHT + (255,))
        return img

    with tempfile.TemporaryDirectory(prefix="rt-exp-") as td:
        mix_wav = Path(td) / "explainer_mix.wav"
        build_audio_mix(events, total_dur, mix_wav, include_heartbeat=True)
        pipe_frames_to_mp4(
            W,
            H,
            FPS,
            total_dur,
            mix_wav,
            master_out,
            draw_frame,
            crf=19,
            poster_out=poster_out,
            poster_sec=buzzer_at + 0.35,
        )

    # Create lightweight web-optimized 720p MP4 (<3.5 MB) for instant GitHub Pages streaming
    subprocess.run(
        [
            FFMPEG_BIN,
            "-y",
            "-i",
            str(master_out),
            "-vf",
            "scale=1280:720:flags=lanczos",
            "-c:v",
            "libx264",
            "-preset",
            "slow",
            "-crf",
            "25",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-movflags",
            "+faststart",
            str(web_out),
        ],
        check=True,
        capture_output=True,
    )

    # Create crisp lightweight README preview GIF (highlights key scenes: hook -> setup -> buzzer -> ecosystem -> CTA)
    with tempfile.TemporaryDirectory(prefix="rt-gif-") as td:
        pal = Path(td) / "palette.png"
        # Speed-ramped 9-second high-energy silent highlight loop of the full explainer for README
        vf_base = (
            f"select='between(t,1.5,3.2)+between(t,{s2_start+1.0:.2f},{s2_start+3.5:.2f})"
            f"+between(t,{buzzer_at-0.9:.2f},{buzzer_at+1.5:.2f})"
            f"+between(t,{s4_start+1.5:.2f},{s4_start+3.3:.2f})"
            f"+between(t,{s5_start+0.4:.2f},{s5_start+2.0:.2f})',setpts=N/12/TB,scale=720:-1:flags=lanczos"
        )
        subprocess.run(
            [FFMPEG_BIN, "-y", "-i", str(master_out), "-vf", f"{vf_base},palettegen=max_colors=96:stats_mode=diff", str(pal)],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            [
                FFMPEG_BIN,
                "-y",
                "-i",
                str(master_out),
                "-i",
                str(pal),
                "-lavfi",
                f"{vf_base} [x]; [x][1:v] paletteuse=dither=bayer:bayer_scale=3",
                str(gif_out),
            ],
            check=True,
            capture_output=True,
        )

    return {
        "duration_sec": round(total_dur, 2),
        "master_bytes": master_out.stat().st_size,
        "web_bytes": web_out.stat().st_size,
        "gif_bytes": gif_out.stat().st_size,
        "poster_bytes": poster_out.stat().st_size,
    }


def render_vertical_short(
    variant: str,
    repo_root: Path,
    audio_dir: Path,
    out_mp4: Path,
    assets: Dict[str, Image.Image],
) -> Dict[str, object]:
    """Render 1080x1920 30fps viral YouTube Short / TikTok / Instagram Reel."""
    W, H, FPS = 1080, 1920, 30
    sounds = repo_root / "native-ios/RandomTimer/Resources/Sounds"
    callouts = repo_root / "native-ios/RandomTimer/Resources/Audio"

    phone_setup = make_phone_mockup(assets["setup"], 830)
    phone_running = make_phone_mockup(assets["running"], 830)
    phone_running_glow = make_phone_mockup(assets["running"], 830, glow_color=CRIMSON_BRIGHT, glow_alpha=230)
    phone_settings = make_phone_mockup(assets["settings"], 830)
    icon_sq = assets["icon"].resize((180, 180), Image.Resampling.LANCZOS)
    icon_mask = Image.new("L", (180, 180), 0)
    ImageDraw.Draw(icon_mask).rounded_rectangle((0, 0, 180, 180), radius=40, fill=255)

    base = make_base_canvas(W, H, glow_strength=0.38, glow_center=(0.50, 0.38))
    base_hot = make_base_canvas(W, H, glow_strength=0.86, glow_center=(0.50, 0.42))
    f_badge = _pick_font(FONT_SANS_CANDIDATES, 30)
    f_title = _pick_font(FONT_BOLD_CANDIDATES, 82)
    f_big = _pick_font(FONT_BOLD_CANDIDATES, 112)
    f_sub = _pick_font(FONT_SANS_CANDIDATES, 36)
    f_mono = _pick_font(FONT_MONO_CANDIDATES, 34)

    if variant == "reaction_test":
        d_hook = probe_duration(audio_dir / "s1_hook.wav")
        d_build = probe_duration(audio_dir / "s1_build.wav")
        d_cta = probe_duration(audio_dir / "s1_cta.wav")

        t_hook = 0.10
        t_build = t_hook + d_hook + 0.15
        t_wait = t_build + d_build + 0.10
        t_fire = t_wait + 2.35  # unpredictable silence!
        t_callout = t_fire + 0.95
        t_cta = t_callout + 2.35
        total_dur = t_cta + d_cta + 0.65

        events = [
            AudioTrackEvent(audio_dir / "s1_hook.wav", t_hook, gain_db=2.0),
            AudioTrackEvent(audio_dir / "s1_build.wav", t_build, gain_db=2.0),
            AudioTrackEvent(sounds / "buzzer.mp3", t_fire, gain_db=-4.0, max_duration=1.05),
            AudioTrackEvent(callouts / "cmd_instant_response_go.mp3", t_callout, gain_db=1.5),
            AudioTrackEvent(audio_dir / "s1_cta.wav", t_cta, gain_db=2.0),
        ]
        captions = [
            (t_hook, t_build, "Don't blink. When the buzzer fires, throw a 1-2 combo."),
            (t_build, t_wait, "Stay loose. Hands up. You don't know when it's coming."),
            (t_wait, t_fire, "WAIT FOR THE RANDOM CUE..."),
            (t_fire, t_cta, "GO!! THROW THE 1-2 COMBO NOW!"),
            (t_cta, total_dur, "Too slow? Train random cues free on iOS, Android, and Apple Watch."),
        ]

        def frame_fn(t: float) -> Image.Image:
            fired = t >= t_fire
            flash = max(0.0, 1.0 - (t - t_fire) / 0.55) if fired else 0.0
            img = Image.blend(base, base_hot, flash) if flash > 0.01 else base.copy()
            d = ImageDraw.Draw(img)
            # Safe top header (y >= 150px clears status bar / Shorts UI)
            if t < t_cta:
                badge = "LIVE REFLEX TEST" if not fired else "CUE FIRED • GO!"
                draw_pill(d, (W // 2, 165), badge, f_badge, bg=CRIMSON_BRIGHT if fired else CRIMSON, anchor="mt")
                if t < t_build:
                    d.text((W // 2, 248), "TEST YOUR FIGHT REFLEXES", font=f_title, fill=TEXT_HEX, anchor="mt")
                    pm = phone_setup
                elif not fired:
                    d.text((W // 2, 248), "HANDS UP. DON'T BLINK.", font=f_title, fill=TEXT_HEX, anchor="mt")
                    pm = phone_running
                else:
                    d.text((W // 2, 248), "EXPLODE! 1-2 COMBO!", font=f_big, fill=CRIMSON_BRIGHT, anchor="mt")
                    pm = phone_running_glow
                shake = int(math.sin((t - t_fire) * 70) * 18 * flash) if fired else 0
                px = (W - pm.width) // 2 + shake
                img.alpha_composite(pm, (px, 355))
            else:
                lt = t - t_cta
                p = ease_out_cubic(lt / 0.45)
                draw_pill(d, (W // 2, 170), "COMMENT YOUR REACTION", f_badge, bg=CRIMSON, anchor="mt")
                img.paste(icon_sq, (W // 2 - 90, int(270 + (1.0 - p) * 20)), icon_mask)
                d.text((W // 2, 485), "RANDOM TACTICAL TIMER", font=f_title, fill=TEXT_HEX, anchor="mt")
                d.text((W // 2, 590), "Train reaction, not rhythm.", font=f_sub, fill=CRIMSON_BRIGHT, anchor="mt")
                watch = make_watch_mockup(280, lt, alarm_flash=0.4)
                img.alpha_composite(watch, (W // 2 - watch.width // 2, 660))
                draw_pill(d, (W // 2, 1110), "FREE • iOS • WATCH • ANDROID", f_badge, bg=CRIMSON, pad_x=36, pad_y=18, anchor="mm")

            for cs, ce, ctxt in captions:
                if cs <= t < ce:
                    prog = (t - cs) / max(0.01, ce - cs)
                    img = draw_kinetic_caption(img, ctxt, prog, W // 2 - 26, 1370, 840, font_size=60)
                    break
            return img

    elif variant == "zero_ads_vs_subs":
        d_hook = probe_duration(audio_dir / "s2_hook.wav")
        d_body = probe_duration(audio_dir / "s2_body.wav")
        d_cta = probe_duration(audio_dir / "s2_cta.wav")

        t_hook = 0.10
        t_body = t_hook + d_hook + 0.15
        t_bell = t_body + d_body + 0.10
        t_callout = t_bell + 0.55
        t_cta = t_callout + 2.40
        total_dur = t_cta + d_cta + 0.65

        events = [
            AudioTrackEvent(audio_dir / "s2_hook.wav", t_hook, gain_db=2.0),
            AudioTrackEvent(audio_dir / "s2_body.wav", t_body, gain_db=2.0),
            AudioTrackEvent(sounds / "bell.mp3", t_bell, gain_db=-3.5, max_duration=1.1),
            AudioTrackEvent(callouts / "cmd_no_hesitation_move.mp3", t_callout, gain_db=1.5),
            AudioTrackEvent(audio_dir / "s2_cta.wav", t_cta, gain_db=2.0),
        ]
        captions = [
            (t_hook, t_body, "Why does a boxing timer want $10 a month AND show ads?"),
            (t_body, t_bell, "Free with zero ads, lock-screen alerts, Apple Watch haptics, and one-time Pro."),
            (t_bell, t_cta, "REAL PRO AI VOICE CUE: No hesitation, move!"),
            (t_cta, total_dur, "Ditch predictable clocks. Free on App Store & Google Play."),
        ]

        def frame_fn(t: float) -> Image.Image:
            img = base.copy()
            d = ImageDraw.Draw(img)
            if t < t_body:
                draw_pill(d, (W // 2, 165), "STOP RENTING A STOPWATCH", f_badge, bg=CRIMSON, anchor="mt")
                d.text((W // 2, 250), "$9.99/MO + ADS?!", font=f_big, fill=CRIMSON_BRIGHT, anchor="mt")
                # Contrast card
                d.rounded_rectangle((90, 415, W - 90, 725), radius=28, fill=(36, 16, 20, 240), outline=CRIMSON, width=3)
                d.text((140, 455), "OTHER TIMER APPS", font=f_mono, fill=CRIMSON_BRIGHT)
                d.text((140, 520), "✕  Forced monthly subscriptions", font=f_sub, fill=TEXT_HEX)
                d.text((140, 585), "✕  Popup ads mid-sparring", font=f_sub, fill=TEXT_HEX)
                d.text((140, 650), "✕  Predictable fixed round bells", font=f_sub, fill=TEXT_HEX)

                d.rounded_rectangle((90, 775, W - 90, 1110), radius=28, fill=(16, 32, 26, 240), outline=EMERALD, width=3)
                d.text((140, 815), "RANDOM TACTICAL TIMER", font=f_mono, fill=EMERALD)
                d.text((140, 880), "✓  Free forever • Zero ads", font=f_sub, fill=TEXT_HEX)
                d.text((140, 945), "✓  Unpredictable random cues", font=f_sub, fill=TEXT_HEX)
                d.text((140, 1010), "✓  Optional one-time Pro upgrade", font=f_sub, fill=TEXT_HEX)
            elif t < t_cta:
                fired = t >= t_bell
                draw_pill(d, (W // 2, 165), "PRO VOICE + SOUND ARSENAL" if fired else "ZERO ADS • BUILT FOR FIGHTERS", f_badge, bg=EMERALD if not fired else CRIMSON_BRIGHT, anchor="mt")
                d.text((W // 2, 248), "NO HESITATION. MOVE!" if fired else "LOCK-SCREEN + WATCH READY", font=f_title, fill=TEXT_HEX, anchor="mt")
                pm = phone_settings if fired else phone_setup
                img.alpha_composite(pm, ((W - pm.width) // 2, 355))
            else:
                draw_pill(d, (W // 2, 170), "LINK IN BIO • FREE DOWNLOAD", f_badge, bg=CRIMSON, anchor="mt")
                img.paste(icon_sq, (W // 2 - 90, 290), icon_mask)
                d.text((W // 2, 510), "RANDOM TACTICAL TIMER", font=f_title, fill=TEXT_HEX, anchor="mt")
                d.text((W // 2, 620), "Zero Ads. Zero Subscriptions Required.", font=f_sub, fill=EMERALD, anchor="mt")
                img.alpha_composite(phone_running, ((W - phone_running.width) // 2, 700))

            for cs, ce, ctxt in captions:
                if cs <= t < ce:
                    prog = (t - cs) / max(0.01, ce - cs)
                    img = draw_kinetic_caption(img, ctxt, prog, W // 2 - 26, 1385, 840, font_size=58)
                    break
            return img

    else:  # sparring_drill
        d_hook = probe_duration(audio_dir / "s3_hook.wav")
        d_body = probe_duration(audio_dir / "s3_body.wav")
        d_cta = probe_duration(audio_dir / "s3_cta.wav")

        t_hook = 0.10
        t_body = t_hook + d_hook + 0.15
        t_fire = t_body + d_body + 0.10
        t_callout = t_fire + 0.90
        t_cta = t_callout + 2.40
        total_dur = t_cta + d_cta + 0.65

        events = [
            AudioTrackEvent(audio_dir / "s3_hook.wav", t_hook, gain_db=2.0),
            AudioTrackEvent(audio_dir / "s3_body.wav", t_body, gain_db=2.0),
            AudioTrackEvent(sounds / "buzzer.mp3", t_fire, gain_db=-4.5, max_duration=1.0),
            AudioTrackEvent(callouts / "cmd_reset_and_attack.mp3", t_callout, gain_db=1.5),
            AudioTrackEvent(audio_dir / "s3_cta.wav", t_cta, gain_db=2.0),
        ]
        captions = [
            (t_hook, t_body, "Your sparring partner reads you because you train on a predictable clock."),
            (t_body, t_fire, "3 steps: Set 5–20s random window. Turn on Loop Mode. Explode on every cue."),
            (t_fire, t_cta, "RESET AND ATTACK!! Real combat reflex pressure."),
            (t_cta, total_dur, "Save this drill for your next bag session. Free on iOS and Android."),
        ]

        def frame_fn(t: float) -> Image.Image:
            fired = t >= t_fire
            flash = max(0.0, 1.0 - (t - t_fire) / 0.5) if fired else 0.0
            img = Image.blend(base, base_hot, flash) if flash > 0.01 else base.copy()
            d = ImageDraw.Draw(img)
            if t < t_body:
                draw_pill(d, (W // 2, 165), "SPARRING REACTION FIX", f_badge, bg=CRIMSON, anchor="mt")
                d.text((W // 2, 250), "STOP TELEGRAPHING.", font=f_title, fill=TEXT_HEX, anchor="mt")
                img.alpha_composite(phone_running, ((W - phone_running.width) // 2, 360))
            elif t < t_cta:
                draw_pill(d, (W // 2, 165), "3-STEP CHAOS DRILL", f_badge, bg=CRIMSON_BRIGHT if fired else CRIMSON, anchor="mt")
                d.text((W // 2, 248), "RESET & ATTACK!" if fired else "5s–20s LOOP PROTOCOL", font=f_title, fill=CRIMSON_BRIGHT if fired else TEXT_HEX, anchor="mt")
                steps_txt = [
                    ("01", "Set 5s – 20s random range"),
                    ("02", "Toggle Loop Mode ON (hands-free)"),
                    ("03", "Explode on buzzer / voice callout"),
                ]
                sy = 375
                lt = t - t_body
                for i, (num, txt) in enumerate(steps_txt):
                    active = (lt >= i * 2.4) or fired
                    d.rounded_rectangle((88, sy, W - 88, sy + 112), radius=20, fill=PANEL_HEX + (245,), outline=CRIMSON_BRIGHT if active else LINE_HEX, width=3 if active else 2)
                    draw_pill(d, (112, sy + 26), num, f_mono, bg=CRIMSON if active else (46, 46, 58), pad_x=18, pad_y=8)
                    d.text((228, sy + 36), txt, font=_pick_font(FONT_SANS_CANDIDATES, 34), fill=TEXT_HEX)
                    sy += 132
                pm = phone_running_glow if fired else phone_setup
                pm_small = pm.resize((int(pm.width * 0.56), int(pm.height * 0.56)), Image.Resampling.LANCZOS)
                img.alpha_composite(pm_small, ((W - pm_small.width) // 2, 785))
            else:
                draw_pill(d, (W // 2, 170), "SAVE THIS DRILL", f_badge, bg=CRIMSON, anchor="mt")
                img.paste(icon_sq, (W // 2 - 90, 285), icon_mask)
                d.text((W // 2, 500), "RANDOM TACTICAL TIMER", font=f_title, fill=TEXT_HEX, anchor="mt")
                d.text((W // 2, 600), "BOXING • MMA • BJJ • HIIT", font=f_mono, fill=CRIMSON_BRIGHT, anchor="mt")
                watch = make_watch_mockup(280, t - t_cta, alarm_flash=0.35)
                img.alpha_composite(watch, (W // 2 - watch.width // 2, 680))
                draw_pill(d, (W // 2, 1130), "FREE ON APP STORE & GOOGLE PLAY", f_badge, bg=CRIMSON, pad_x=32, pad_y=18, anchor="mm")

            for cs, ce, ctxt in captions:
                if cs <= t < ce:
                    prog = (t - cs) / max(0.01, ce - cs)
                    img = draw_kinetic_caption(img, ctxt, prog, W // 2 - 26, 1385, 840, font_size=58)
                    break
            return img

    with tempfile.TemporaryDirectory(prefix=f"rt-short-{variant}-") as td:
        mix_wav = Path(td) / f"{variant}.wav"
        build_audio_mix(events, total_dur, mix_wav, include_heartbeat=True)
        pipe_frames_to_mp4(W, H, FPS, total_dur, mix_wav, out_mp4, frame_fn, crf=20)

    return {"variant": variant, "duration_sec": round(total_dur, 2), "bytes": out_mp4.stat().st_size}


NARRATION_SCRIPTS: Dict[str, str] = {
    "exp_s1.wav": "Fixed round timers train rhythm. Real fights do not.",
    "exp_s2.wav": "Set a random window. The countdown stays hidden so you never anticipate the alarm.",
    "exp_s3.wav": "Wait for the buzzer or tactical voice cue, then explode instantly.",
    "exp_s4.wav": "Loop mode repeats drills hands-free on iPhone, Apple Watch, and Android.",
    "exp_s5.wav": "Free to start with zero ads. Download Random Tactical Timer today.",
    "s1_hook.wav": "Do not blink. When the buzzer fires, throw a one-two combo.",
    "s1_body.wav": "Hidden countdowns kill anticipation and build real fight-speed reflexes.",
    "s1_cta.wav": "Free on App Store and Google Play. Zero ads.",
    "s2_hook.wav": "Why does a boxing timer want ten dollars a month and still show ads?",
    "s2_body.wav": "Random Tactical Timer runs free with zero ads, hidden countdowns, and Apple Watch haptics.",
    "s2_cta.wav": "Upgrade once if you want sixty-minute Pro windows. Download free today.",
    "s3_hook.wav": "Stop training on predictable three-minute bells.",
    "s3_body.wav": "Set random sparring windows so every reset and scramble hits by surprise.",
    "s3_cta.wav": "Save this drill. Random Tactical Timer on iOS, Apple Watch, and Android.",
}


def required_audio_files(mode: str) -> List[str]:
    files: List[str] = []
    if mode in ("all", "explainer"):
        files.extend(f"exp_s{i}.wav" for i in range(1, 6))
    if mode in ("all", "shorts"):
        files.extend(
            [
                "s1_hook.wav", "s1_body.wav", "s1_cta.wav",
                "s2_hook.wav", "s2_body.wav", "s2_cta.wav",
                "s3_hook.wav", "s3_body.wav", "s3_cta.wav",
            ]
        )
    return files


def _resolve_safe_build_dir(candidate: Path, repo_root: Path) -> Path:
    """Restrict generated audio/video outputs to repo build/ or system temp directory."""
    resolved = candidate.resolve()
    allowed_roots = ((repo_root / "build").resolve(), Path(tempfile.gettempdir()).resolve())
    for root in allowed_roots:
        try:
            resolved.relative_to(root)
            return resolved
        except ValueError:
            continue
    raise ValueError(f"Audio/output directory must live under build/ or temp dir: {candidate}")


def generate_missing_narration(audio_dir: Path, filenames: List[str], repo_root: Path = REPO_ROOT) -> List[str]:
    """Generate deterministic local fallback narration WAVs via macOS `say` or silent ffmpeg tone bed."""
    safe_dir = _resolve_safe_build_dir(audio_dir, repo_root)
    safe_dir.mkdir(parents=True, exist_ok=True)
    generated: List[str] = []
    say_bin = shutil.which("say")
    for fname in filenames:
        if fname not in NARRATION_SCRIPTS:
            raise ValueError(f"Unknown narration filename: {fname}")
        target = (safe_dir / fname).resolve()
        if target.parent != safe_dir:
            raise ValueError(f"Invalid narration path: {fname}")
        if target.is_file():
            continue
        text = NARRATION_SCRIPTS[fname]
        if say_bin:
            aiff = target.with_suffix(".aiff")
            subprocess.run([say_bin, "-r", "185", "-o", str(aiff), text], check=True)
            subprocess.run(
                [FFMPEG_BIN, "-y", "-i", str(aiff), "-ar", "48000", "-ac", "1", str(target)],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            aiff.unlink(missing_ok=True)
        else:
            dur = max(2.0, min(6.0, len(text.split()) * 0.35))
            subprocess.run(
                [
                    FFMPEG_BIN, "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono",
                    "-t", f"{dur:.2f}", str(target),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        generated.append(fname)
    return generated


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Build Random Tactical Timer explainer & viral Shorts videos ($0 local render).")
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument("--audio-dir", type=Path, default=REPO_ROOT / "build" / "viral-audio")
    parser.add_argument("--out-dir", type=Path, default=REPO_ROOT / "build" / "viral-videos")
    parser.add_argument("--mode", choices=("all", "explainer", "shorts"), default="all")
    parser.add_argument("--generate-narration", action="store_true", help="Synthesize missing narration WAVs locally before rendering.")
    parser.add_argument("--check-only", action="store_true", help="Validate source assets & mode narration availability without encoding.")
    args = parser.parse_args(argv)

    required_repo_files = [
        args.repo_root / "marketing/site/assets/app-setup.webp",
        args.repo_root / "marketing/site/assets/app-running.webp",
        args.repo_root / "native-ios/fastlane/screenshots/en-US/3_alarm.png",
        args.repo_root / "native-android/fastlane/metadata/android/en-US/images/phoneScreenshots/3_voice.png",
        args.repo_root / "native-ios/RandomTimer/Resources/Sounds/buzzer.mp3",
        args.repo_root / "native-ios/RandomTimer/Resources/Sounds/bell.mp3",
        args.repo_root / "native-ios/RandomTimer/Resources/Audio/cmd_instant_response_go.mp3",
        args.repo_root / "native-ios/RandomTimer/Resources/Audio/cmd_no_hesitation_move.mp3",
        args.repo_root / "native-ios/RandomTimer/Resources/Audio/cmd_reset_and_attack.mp3",
    ]
    missing = [str(p) for p in required_repo_files if not p.is_file()]
    if missing:
        print(json.dumps({"ok": False, "missing_repo_assets": missing}, indent=2))
        return 1

    needed_wavs = required_audio_files(args.mode)
    if args.generate_narration:
        generate_missing_narration(args.audio_dir, needed_wavs)
    missing_wavs = [str(args.audio_dir / w) for w in needed_wavs if not (args.audio_dir / w).is_file()]

    if args.check_only:
        ok = len(missing_wavs) == 0
        print(
            json.dumps(
                {
                    "ok": ok,
                    "repo_assets_verified": len(required_repo_files),
                    "narration_wavs_required": len(needed_wavs),
                    "missing_narration_wavs": missing_wavs,
                    "hint": "Pass --generate-narration or provide Gemini TTS WAVs in --audio-dir." if missing_wavs else None,
                },
                indent=2,
            )
        )
        return 0 if ok else 1

    if missing_wavs:
        print(
            json.dumps(
                {
                    "ok": False,
                    "missing_narration_wavs": missing_wavs,
                    "hint": "Re-run with --generate-narration or pass --audio-dir containing the narration WAVs.",
                },
                indent=2,
            )
        )
        return 1

    args.out_dir.mkdir(parents=True, exist_ok=True)
    assets = load_ui_assets(args.repo_root)
    report: Dict[str, object] = {"ok": True, "outputs": {}}

    if args.mode in ("all", "explainer"):
        exp_info = render_explainer_16x9(
            repo_root=args.repo_root,
            audio_dir=args.audio_dir,
            master_out=args.out_dir / "00_youtube_explainer_1080p.mp4",
            web_out=args.repo_root / "marketing/site/assets/explainer-16x9.mp4",
            poster_out=args.repo_root / "marketing/site/assets/explainer-poster.jpg",
            vtt_out=args.repo_root / "marketing/site/assets/explainer.vtt",
            gif_out=args.repo_root / "screenshots/explainer-preview.gif",
            assets=assets,
        )
        report["outputs"]["explainer_16x9"] = exp_info

    if args.mode in ("all", "shorts"):
        shorts_map = [
            ("reaction_test", args.out_dir / "01_short_reaction_test_9x16.mp4"),
            ("zero_ads_vs_subs", args.out_dir / "02_short_zero_ads_vs_subs_9x16.mp4"),
            ("sparring_drill", args.out_dir / "03_short_sparring_drill_9x16.mp4"),
        ]
        for variant, target in shorts_map:
            report["outputs"][variant] = render_vertical_short(variant, args.repo_root, args.audio_dir, target, assets)

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
