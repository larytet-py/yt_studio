#!/usr/bin/env python3
"""
Generate a YouTube-ready MP4 from a script.md.

Parses *[Show: ...]* directives to switch charts/screenshots, generates
TTS speech for all > "..." blockquotes, burns English subtitles, and
concatenates clips into one video.

Usage:
    python generate_video.py script.md
    python generate_video.py script.md --voice en-US-JennyNeural --output out.mp4

Image naming (place files next to script.md):
    positions.png      matched by hints containing "positions"
    trades.png         matched by hints containing "trades" or "7-day"
    GDX_daily.png      matched by hints containing "GDX"
    IWM_daily.png      matched by hints containing "IWM"
    VXX_daily.png      matched by hints containing "VXX"
    TLT_daily.png      matched by hints containing "TLT"
    NVDA_daily.png     matched by hints containing "NVDA"
    (PNG, JPG, JPEG all accepted)
"""

import argparse
import asyncio
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import edge_tts
import httpx
from PIL import Image, ImageDraw, ImageFont

VIDEO_W = 1920
VIDEO_H = 1080
DEFAULT_VOICE = "en-US-GuyNeural"
DEFAULT_11LABS_VOICE = "VNp7TCmzjvl4d8J84w0p"  # Arkady
# "Ifu36BnEjjIY932etsqk"  # Nate
# "zrXF647lBHWnZw1DpFti"  # Brian Carmichael - Natural, Warm, Podcast Voice
TICKERS = ["GDX", "IWM", "VXX", "TLT", "NVDA"]
IMAGE_EXTS = (".png", ".jpg", ".jpeg")


@dataclass
class Segment:
    image_hint: str
    text: str           # spoken by TTS
    subtitle_text: str  # shown in SRT subtitles (defaults to text)
    slide_title: str = ""                              # set when part of a *[Slide: ...]*
    slide_lines: list[str] = field(default_factory=list)  # slide lines (all, or those visible so far)
    slide_split: bool = True  # True: audio split evenly across lines; False: one step, lines as given


def parse_title(md_path: Path) -> str | None:
    heading = None
    for line in md_path.read_text(encoding="utf-8").splitlines():
        directive = re.fullmatch(r"\*\[Title:\s*(\S(?:.*?\S)?)\s*\]\*", line.strip())
        if directive:
            return directive.group(1)
        if heading is None and line.startswith("# "):
            heading = line[2:].strip() or None
    return heading


def clean_for_tts(text: str) -> str:
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"_(.+?)_", r"\1", text)
    text = re.sub(r"\*(.+?)\*", r"\1", text)
    text = re.sub(r"`(.+?)`", r"\1", text)
    return text.strip()


def parse_script(md_path: Path) -> list[Segment]:
    """
    One segment per blockquote line. *[Show: ...]* updates the current image hint.

    A blockquote may annotate TTS voice separately from the subtitle:
        > subtitle text *[Voice over tts spoken text]*
    If no *[Voice over ...]* marker is present, both TTS and subtitle use the same text.
    """
    segments: list[Segment] = []
    current_hint = ""
    slide: Segment | None = None  # slide segment being collected

    voiced: list[Segment] = []  # per-bullet voiced steps of the current slide

    def close_slide() -> None:
        nonlocal slide, voiced
        if slide is not None:
            if voiced:
                # unvoiced trailing bullets appear with the last step
                voiced[-1].slide_lines = list(slide.slide_lines)
                segments.extend(voiced)
            elif slide.text and slide.slide_lines:
                segments.append(slide)
        slide = None
        voiced = []

    for raw in md_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()

        m = re.match(r"^\*\[Show:\s*(.+?)\]\*$", line)
        if m:
            close_slide()
            current_hint = m.group(1)
            continue

        m = re.match(r"^\*\[Slide:\s*(.+?)\]\*$", line)
        if m:
            close_slide()
            slide = Segment(image_hint="", text="", subtitle_text="", slide_title=m.group(1))
            continue

        if slide is not None:
            m = re.match(r"^[-*]\s+(.+)", line)
            if m:
                body = m.group(1).strip()
                # optional subtitle at the very end: *[Subtitle ...]* (exact figures; the voice may round)
                sub = None
                sm = re.match(r"(?i)^(.*?)\s*\*?\[subtitles?\s+([^\[\]]+)\]\*?\s*$", body)
                if sm:
                    body, sub = sm.group(1).strip(), clean_for_tts(sm.group(2))
                # optional narration at the end: *[Voice over ...]* or [Voice over ...] or [...]
                vm = re.match(r"(?i)^(.*?)\s*\*?\[(?:(?:voice\s*over|voiceover|voide|vo)\s*:?\s+)?([^\[\]]+)\]\*?$", body)
                if vm and vm.group(1):
                    bullet, voice = vm.group(1).strip(), clean_for_tts(vm.group(2))
                    slide.slide_lines.append(bullet)
                    voiced.append(Segment(
                        image_hint="", text=voice, subtitle_text=sub or voice,
                        slide_title=slide.slide_title,
                        slide_lines=list(slide.slide_lines), slide_split=False))
                else:
                    slide.slide_lines.append(body)
                continue

        m = re.match(r"^>\s*(.*)", line)
        if m:
            txt = m.group(1).strip().strip('"')
            if not txt:
                continue
            vo_match = re.match(r"^(.*?)\s*\*\[Voice over\s+(.+?)\]\*$", txt)
            if vo_match:
                srt = clean_for_tts(vo_match.group(1).strip())
                tts = clean_for_tts(vo_match.group(2).strip())
            else:
                tts = clean_for_tts(txt)
                srt = tts
            if tts:
                if slide is not None and voiced:
                    voiced.append(Segment(
                        image_hint="", text=tts, subtitle_text=srt,
                        slide_title=slide.slide_title,
                        slide_lines=list(slide.slide_lines), slide_split=False))
                elif slide is not None:
                    # all narration of a slide is one audio piece
                    slide.text = f"{slide.text} {tts}".strip()
                    slide.subtitle_text = f"{slide.subtitle_text} {srt}".strip()
                else:
                    segments.append(Segment(image_hint=current_hint, text=tts, subtitle_text=srt))

    close_slide()
    return segments


def find_image(hint: str, folder: Path) -> Optional[Path]:
    """
    Resolve a Show: hint to an image file.
    Priority: exact filename > ticker match > "trades" > "positions".
    Falls back to any file whose stem contains the keyword.
    """
    exact = folder / hint
    if exact.suffix.lower() in IMAGE_EXTS and exact.exists():
        return exact

    hint_up = hint.upper()

    for ticker in TICKERS:
        if ticker in hint_up:
            for stem in (f"{ticker}_daily", ticker):
                for ext in IMAGE_EXTS:
                    p = folder / (stem + ext)
                    if p.exists():
                        return p
            for f in sorted(folder.iterdir()):
                if ticker.lower() in f.stem.lower() and f.suffix.lower() in IMAGE_EXTS:
                    return f

    if "trade" in hint.lower() or "7-day" in hint.lower():
        for stem in ("trades", "7day_trades", "7-day"):
            for ext in IMAGE_EXTS:
                p = folder / (stem + ext)
                if p.exists():
                    return p
        for f in sorted(folder.iterdir()):
            if "trade" in f.stem.lower() and f.suffix.lower() in IMAGE_EXTS:
                return f

    if "position" in hint.lower():
        for stem in ("positions", "position"):
            for ext in IMAGE_EXTS:
                p = folder / (stem + ext)
                if p.exists():
                    return p
        for f in sorted(folder.iterdir()):
            if "position" in f.stem.lower() and f.suffix.lower() in IMAGE_EXTS:
                return f

    return None



SLIDE_BG = (15, 20, 25)
SLIDE_ACCENT = (86, 182, 255)
SLIDE_TEXT = (240, 244, 248)
SLIDE_DIM = (125, 138, 152)
FONT_BOLD_CANDIDATES = (
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
)
FONT_REG_CANDIDATES = (
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
)


def _font(candidates: tuple[str, ...], size: int) -> ImageFont.FreeTypeFont:
    for c in candidates:
        if os.path.exists(c):
            return ImageFont.truetype(c, size)
    return ImageFont.load_default(size)


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, max_w: int) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if cur and draw.textlength(trial, font=font) > max_w:
            lines.append(cur)
            cur = w
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


def render_slide(title: str, lines: list[str], out: Path) -> Path:
    """Dark slide: title on top, bullet lines below; the newest line is highlighted."""
    img = Image.new("RGB", (VIDEO_W, VIDEO_H), SLIDE_BG)
    d = ImageDraw.Draw(img)
    margin = 140
    title_font = _font(FONT_BOLD_CANDIDATES, 84)
    body_size = 56 if len(lines) <= 6 else 44
    body_font = _font(FONT_REG_CANDIDATES, body_size)
    bold_font = _font(FONT_BOLD_CANDIDATES, body_size)

    y = 110
    for tl in _wrap(d, title, title_font, VIDEO_W - 2 * margin):
        d.text((margin, y), tl, font=title_font, fill=SLIDE_TEXT)
        y += 100
    d.rectangle((margin, y + 10, margin + 220, y + 16), fill=SLIDE_ACCENT)
    y += 70

    indent = 60
    line_h = int(body_size * 1.3)
    gap = int(body_size * 0.5)
    for i, text in enumerate(lines):
        newest = i == len(lines) - 1
        font = bold_font if newest else body_font
        color = SLIDE_TEXT if newest else SLIDE_DIM
        d.ellipse((margin, y + body_size * 0.4, margin + 18, y + body_size * 0.4 + 18),
                  fill=SLIDE_ACCENT if newest else SLIDE_DIM)
        for wl in _wrap(d, text, font, VIDEO_W - 2 * margin - indent):
            d.text((margin + indent, y), wl, font=font, fill=color)
            y += line_h
        y += gap
    img.save(out)
    return out


def secs_to_srt_ts(secs: float) -> str:
    h = int(secs // 3600)
    m = int((secs % 3600) // 60)
    s = int(secs % 60)
    ms = int(round((secs % 1) * 1000))
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


async def tts_to_files_11labs(text: str, audio_path: Path, voice_id: str, api_key: str) -> None:
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
    headers = {"xi-api-key": api_key, "Content-Type": "application/json"}
    payload = {
        "text": text,
        "model_id": "eleven_multilingual_v2",
        "voice_settings": {"stability": 0.5, "similarity_boost": 0.75},
    }
    async with httpx.AsyncClient(timeout=120) as client:
        response = await client.post(url, headers=headers, json=payload)
        response.raise_for_status()
    audio_path.write_bytes(response.content)


def write_full_srt(srt_path: Path, subtitle_text: str, duration: float) -> None:
    end = secs_to_srt_ts(duration)
    srt_path.write_text(f"1\n00:00:00,000 --> {end}\n{subtitle_text}\n", encoding="utf-8")


async def tts_to_files(text: str, audio_path: Path, srt_path: Path, voice: str) -> None:
    communicate = edge_tts.Communicate(text, voice=voice)
    submaker = edge_tts.SubMaker()
    with open(audio_path, "wb") as af:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                af.write(chunk["data"])
            elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                submaker.feed(chunk)
    srt_path.write_text(submaker.get_srt(), encoding="utf-8")


def rewrite_srt_text(srt_path: Path, subtitle_text: str) -> None:
    """Replace per-word SRT entries with a single block spanning the same time range."""
    content = srt_path.read_text(encoding="utf-8").strip()
    blocks = re.split(r"\n\n+", content)
    if not blocks:
        return
    first_m = re.search(r"(\d+:\d+:\d+,\d+)\s+-->", blocks[0])
    last_m = re.search(r"-->\s+(\d+:\d+:\d+,\d+)", blocks[-1])
    if not first_m or not last_m:
        return
    srt_path.write_text(
        f"1\n{first_m.group(1)} --> {last_m.group(1)}\n{subtitle_text}\n",
        encoding="utf-8",
    )


def audio_duration(path: Path) -> float:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True, check=True,
    )
    return float(r.stdout.strip())


def make_blank(path: Path) -> Path:
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi",
         "-i", f"color=c=black:s={VIDEO_W}x{VIDEO_H}:d=1",
         "-frames:v", "1", str(path)],
        check=True, capture_output=True,
    )
    return path


def build_clip(image: Path, audio: Path, out: Path, duration: float, start: float = 0.0,
               pad: float = 0.5) -> None:
    vf = (
        f"scale={VIDEO_W}:{VIDEO_H}:force_original_aspect_ratio=decrease,"
        f"pad={VIDEO_W}:{VIDEO_H}:(ow-iw)/2:(oh-ih)/2:black"
    )
    total = duration + pad
    print(f"  encoding {total:.1f}s...", flush=True)
    proc = subprocess.Popen(
        [
            "ffmpeg", "-y",
            "-loop", "1", "-i", str(image),
            "-ss", f"{start:.3f}", "-i", str(audio),
            "-vf", vf,
            "-c:v", "libx264", "-preset", "fast", "-crf", "22",
            "-c:a", "aac", "-b:a", "128k",
            "-t", str(total),
            "-pix_fmt", "yuv420p",
            "-progress", "pipe:1",
            str(out),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    last_pct = -1
    for raw in iter(proc.stdout.readline, b""):
        line = raw.decode(errors="replace").rstrip()
        key, _, val = line.partition("=")
        secs: float | None = None
        if key == "out_time_us":
            try:
                secs = int(val) / 1e6
            except ValueError:
                pass
        if secs is not None:
            pct = min(100, int(secs / total * 100))
            if pct != last_pct and pct % 10 == 0:
                print(f"    {pct}%", flush=True)
                last_pct = pct
    proc.wait()
    if proc.returncode != 0:
        raise subprocess.CalledProcessError(proc.returncode, "ffmpeg")


def srt_ts_to_secs(ts: str) -> float:
    hms, ms = ts.split(",")
    h, m, s = hms.split(":")
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000


def merge_srts(entries: list[tuple[Path, float]], out: Path) -> None:
    idx = 1
    offset = 0.0
    blocks_out: list[str] = []
    for srt_path, clip_dur in entries:
        for block in re.split(r"\n\n+", srt_path.read_text(encoding="utf-8").strip()):
            lines = block.strip().splitlines()
            if len(lines) < 3:
                continue
            m = re.match(r"(\d+:\d+:\d+,\d+)\s+-->\s+(\d+:\d+:\d+,\d+)", lines[1])
            if not m:
                continue
            start = secs_to_srt_ts(srt_ts_to_secs(m.group(1)) + offset)
            end = secs_to_srt_ts(srt_ts_to_secs(m.group(2)) + offset)
            blocks_out.append(f"{idx}\n{start} --> {end}\n" + "\n".join(lines[2:]))
            idx += 1
        offset += clip_dur
    out.write_text("\n\n".join(blocks_out) + "\n", encoding="utf-8")


def concat_clips(clips: list[Path], output: Path) -> None:
    list_txt = output.parent / "_concat_list.txt"
    list_txt.write_text("\n".join(f"file '{c}'" for c in clips), encoding="utf-8")
    result = subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0",
         "-i", str(list_txt), "-c", "copy", str(output)],
        capture_output=False,
        stderr=subprocess.DEVNULL,
    )
    list_txt.unlink(missing_ok=True)
    if result.returncode != 0:
        result.check_returncode()


async def main() -> None:
    parser = argparse.ArgumentParser(description="Generate YouTube video from script.md")
    parser.add_argument("script", help="Path to script.md")
    parser.add_argument("--voice", default=DEFAULT_VOICE)
    parser.add_argument("--output", help="Output MP4 path")
    parser.add_argument("--name", help="Base name for output files (default: parent folder name)")
    parser.add_argument("--title", help="Video title embedded in MP4 metadata")
    parser.add_argument("--use-11labs", action="store_true", help="Use ElevenLabs TTS instead of edge-tts")
    parser.add_argument("--11labs-voice", default=DEFAULT_11LABS_VOICE, dest="eleven_labs_voice",
                        help="ElevenLabs voice ID (default: Adam)")
    args = parser.parse_args()

    eleven_labs_api_key: str | None = None
    if args.use_11labs:
        eleven_labs_api_key = os.environ.get("ELEVEN_LABS_KEY")
        if not eleven_labs_api_key:
            print("Error: ELEVEN_LABS_KEY env var not set", file=sys.stderr)
            sys.exit(1)

    md_path = Path(args.script).resolve()
    folder = md_path.parent
    if args.output:
        output = Path(args.output).resolve()
    else:
        stem = args.name if args.name else folder.name
        output = folder / f"{stem}.mp4"

    segments = parse_script(md_path)
    if not segments:
        print("No segments found.", file=sys.stderr)
        sys.exit(1)
    tts_label = f"ElevenLabs voice={args.eleven_labs_voice}" if args.use_11labs else f"edge-tts voice={args.voice}"
    print(f"Parsed {len(segments)} segments from {md_path.name}  [{tts_label}]")

    with tempfile.TemporaryDirectory(prefix="video_gen_") as tmp_str:
        tmp = Path(tmp_str)
        blank = make_blank(tmp / "blank.png")
        last_image: Path = blank
        clips: list[Path] = []
        srt_entries: list[tuple[Path, float]] = []

        for i, seg in enumerate(segments):
            print(f"\n[{i+1}/{len(segments)}] hint: {seg.image_hint!r}")
            print(f"  text: {seg.text[:80]}{'...' if len(seg.text) > 80 else ''}")

            audio = tmp / f"seg_{i:03d}.mp3"
            srt = tmp / f"seg_{i:03d}.srt"
            clip = tmp / f"clip_{i:03d}.mp4"

            if args.use_11labs:
                await tts_to_files_11labs(seg.text, audio, args.eleven_labs_voice, eleven_labs_api_key)
                dur = audio_duration(audio)
                write_full_srt(srt, seg.subtitle_text, dur)
            else:
                await tts_to_files(seg.text, audio, srt, args.voice)
                if seg.subtitle_text != seg.text:
                    rewrite_srt_text(srt, seg.subtitle_text)
                dur = audio_duration(audio)

            if seg.slide_title and not seg.slide_split:
                img = render_slide(seg.slide_title, seg.slide_lines, tmp / f"slide_{i:03d}.png")
                last_image = img
                print(f"  slide: {seg.slide_title!r}, {len(seg.slide_lines)} lines  duration: {dur:.1f}s")
                build_clip(img, audio, clip, dur)
                clips.append(clip)
            elif seg.slide_title:
                # one audio piece, split evenly across steps; step k shows lines[:k+1]
                n = len(seg.slide_lines)
                step = dur / n
                print(f"  slide: {seg.slide_title!r}, {n} steps of {step:.1f}s")
                for k in range(n):
                    img = render_slide(seg.slide_title, seg.slide_lines[:k + 1],
                                       tmp / f"slide_{i:03d}_{k:02d}.png")
                    sub = tmp / f"clip_{i:03d}_{k:02d}.mp4"
                    last = k == n - 1
                    build_clip(img, audio, sub, step if not last else dur - step * k,
                               start=step * k, pad=0.5 if last else 0.0)
                    clips.append(sub)
                last_image = img
            else:
                img = find_image(seg.image_hint, folder)
                if img:
                    last_image = img
                    print(f"  image: {img.name}  duration: {dur:.1f}s")
                else:
                    print(f"  image: {last_image.name} (fallback)  duration: {dur:.1f}s")

                build_clip(last_image, audio, clip, dur)
                clips.append(clip)
            srt_entries.append((srt, dur + 0.5))

        print(f"\nConcatenating {len(clips)} clips...")
        combined = tmp / "combined.mp4"
        concat_clips(clips, combined)

        print("Merging subtitles...")
        merged_srt = tmp / "merged.srt"
        merge_srts(srt_entries, merged_srt)

        out_srt = output.with_suffix(".srt")
        shutil.copy2(merged_srt, out_srt)

        print("Embedding subtitle track...")
        title = args.title or parse_title(md_path)
        title_args = ["-metadata", f"title={title}"] if title else []
        result = subprocess.run(
            ["ffmpeg", "-y", "-i", str(combined), "-i", str(merged_srt),
             "-c", "copy", "-c:s", "mov_text", "-metadata:s:s:0", "language=eng",
             *title_args, str(output)],
            capture_output=True,
        )
        if result.returncode != 0:
            raise subprocess.CalledProcessError(result.returncode, "ffmpeg")

    size_mb = output.stat().st_size / 1_048_576
    print(f"\nDone: {output}  ({size_mb:.1f} MB)")
    print(f"      {out_srt}  ({out_srt.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    asyncio.run(main())
