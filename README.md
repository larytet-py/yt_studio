# yt_studio - video generator

Generates a YouTube-ready MP4 from a script markdown file using Microsoft Edge neural TTS, chart images, and a soft (muxed) English subtitle track.

## Requirements

- Docker
- Internet access (edge-tts calls Microsoft's TTS service)

## Quickstart

**1. Build the image (once)**

```bash
docker build -t video-gen ~/yt_studio/
```

**2. Write your script** using `template.md` as a starting point. Save it as `<week>/script.md`.

**3. Drop chart images** next to `script.md` - see Image naming below.

**4. Generate the video**

```bash
# from inside the week folder, e.g. ~/yt_studio/04.09.2026/
docker run --rm -v "$(pwd):/data" video-gen /data/script.md --name "$(basename $(pwd))"
```

Output (named after the week folder):
- `04.09.2026.mp4` - 1920x1080 H.264 with embedded subtitle track, ready to upload to YouTube
- `04.09.2026.srt` - standalone subtitle file for manual upload to YouTube Studio

Set the video title with a `*[Title: ...]*` line in `script.md`. The generator uses the first Markdown heading if the script has no title line. Pass `--title` to override either:

```bash
docker run --rm -v "$(pwd):/data" video-gen /data/script.md --name "$(basename $(pwd))" --title "6 Cents Per Trade, 120% Annualized"
```

Custom output path:

```bash
docker run --rm -v "$(pwd):/data" video-gen /data/script.md --output /data/final.mp4
```

## Week folder layout

```
videos/
  Dockerfile
  generate_video.py
  README.md
  template.md
  04.09.2026/
    script.md
    positions.png
    GDX_daily.png
    IWM_daily.png
    VXX_daily.png
    TLT_daily.png
    04.09.2026.mp4    <- generated (soft subtitle track embedded)
    04.09.2026.srt    <- generated (upload to YouTube Studio > Subtitles)
```

## Image naming

Place image files in the same folder as `script.md`. The generator matches `*[Show: ...]*` hints by keyword:

| Hint keyword | File it looks for |
|---|---|
| `GDX` | `GDX_daily.png`, `GDX.png`, or any file with `gdx` in the name |
| `IWM` | `IWM_daily.png`, `IWM.png`, or any file with `iwm` in the name |
| `VXX` | `VXX_daily.png`, `VXX.png`, or any file with `vxx` in the name |
| `TLT` | `TLT_daily.png`, `TLT.png`, or any file with `tlt` in the name |
| `trades` or `7-day` | `trades.png`, `7day_trades.png` |
| `positions` | `positions.png`, `position.png` |

PNG, JPG, and JPEG are all accepted. If no image matches, the previous image stays on screen.

## Voice options

Default voice: `en-US-GuyNeural`. To use a different voice:

```bash
docker run --rm -v "$(pwd):/data" video-gen /data/script.md --voice en-US-JennyNeural
```

Other good voices: `en-US-AriaNeural`, `en-US-DavisNeural`, `en-GB-RyanNeural`

## Uploading to YouTube

After generating the video, upload it with `upload_to_youtube.py`:

```bash
cd ~/yt_studio/11.09.2026
f=$(basename "$PWD"); python3 ~/yt_studio/upload_to_youtube.py "$f.mp4" --srt "$f.srt"
```

The title is read from the MP4's embedded metadata (set via `--title` when generating). Pass `--title "..."` to override it.

**First run** - opens a browser tab to authorise your Google account. After you approve, a token is saved to `.youtube_token.json` and reused on every subsequent run.

**Privacy** - defaults to `public`. Pass `--privacy unlisted` or `--privacy private` to restrict visibility.

**Secrets** - `upload_to_youtube.py` reads `.client_secrets.json` next to itself. Both `.client_secrets.json` and `.youtube_token.json` are gitignored and must never be committed.

Output after a successful upload:
```
Upload complete: https://youtu.be/<video_id>
Captions uploaded.

Done. Video ID: <video_id>
Studio: https://studio.youtube.com/video/<video_id>/edit
```

## Script format

See `template.md` for the full weekly template. Key conventions:

- `*[Show: GDX daily chart]*` - switches the background image for the next spoken segment
- `> "Spoken text here."` - narrated text (one or more blockquotes per image segment)
- Markdown bold (`**text**`) is stripped before TTS
- `*[Slide: Title]*` - starts a dark text slide. Put the slide text as `- bullet` lines and the narration as `>` lines. The slide's narration is one audio piece, split evenly across the bullets: step 1 shows the first bullet, step 2 the first two, and so on. Bullet text is displayed only, never narrated. The slide ends at the next `*[Show: ...]*` or `*[Slide: ...]*`.
  Alternatively, give each bullet its own narration: `- Nov 20: down 50% *[Voice over On November twentieth ...]*`. Each bullet then lasts as long as its own audio, and the slide shows that bullet plus the earlier ones. The `Voice over` label is optional (any `[...]` at the end of the bullet is the narration). Bullet text is shown on screen; the narration is the spoken text and the subtitle.
  To show exact figures in the subtitle while the voice rounds, add `*[Subtitle ...]*` at the end of the bullet (after the voice-over): `- 140 put: 34.65 *[Voice over worth thirty four dollars]* *[Subtitle It was worth 34.65.]*`. Without it the subtitle is the voice text.
