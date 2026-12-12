#!/usr/bin/env python3
"""
Upload a video to YouTube with an optional SRT subtitle track.

Usage:
    # First run - opens browser to authorise
    python upload_to_youtube.py 04.09.2026/04.09.2026.mp4 \
        --srt 04.09.2026/04.09.2026.srt

    # Title is read from the MP4's embedded metadata; pass --title to override
    # Subsequent runs reuse the saved token (no browser needed)
    python upload_to_youtube.py <video.mp4> --srt <file.srt>

Options:
    --title     Video title (required when uploading; omit with --video-id)
    --srt       SRT subtitle file (default: <video>.srt next to the video; required)
    --thumbnail Thumbnail image (default: thumbnail.png next to the video; required)
    --privacy   unlisted | private | public  (default: public)
    --video-id  Skip upload; add captions to this existing video ID instead
    --secrets   Path to client_secrets.json  (default: .client_secrets.json next to this script)
    --token     Path to save/load OAuth token (default: .youtube_token.json next to this script)
"""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

SCOPES = [
    "https://www.googleapis.com/auth/youtube",
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]
HERE = Path(__file__).parent
MAX_THUMBNAIL_BYTES = 2 * 1024 * 1024


def read_mp4_title(video_path: Path) -> str | None:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format_tags=title",
         "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)],
        capture_output=True, text=True,
    )
    title = r.stdout.strip()
    return title if title else None


def get_credentials(secrets_path: Path, token_path: Path) -> Credentials:
    creds = None
    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(str(secrets_path), SCOPES)
            creds = flow.run_local_server(port=0)
        token_path.write_text(creds.to_json())
        print(f"Token saved to {token_path}")
    return creds


def upload_video(youtube, video_path: Path, title: str, privacy: str) -> str:
    body = {
        "snippet": {
            "title": title,
            "description": "",
            "categoryId": "22",  # People & Blogs
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
        },
    }
    media = MediaFileUpload(str(video_path), chunksize=4 * 1024 * 1024, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    print(f"Uploading {video_path.name}...")
    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            pct = int(status.progress() * 100)
            print(f"  {pct}%", flush=True)

    video_id = response["id"]
    print(f"Upload complete: https://youtu.be/{video_id}")
    return video_id


def upload_thumbnail(youtube, video_id: str, thumbnail_path: Path) -> None:
    print(f"Uploading thumbnail from {thumbnail_path.name}...")
    media = MediaFileUpload(str(thumbnail_path), mimetype="image/png", resumable=False)
    youtube.thumbnails().set(videoId=video_id, media_body=media).execute()
    print("Thumbnail uploaded.")


def upload_captions(youtube, video_id: str, srt_path: Path) -> None:
    print(f"Uploading captions from {srt_path.name}...")
    media = MediaFileUpload(str(srt_path), mimetype="application/octet-stream", resumable=False)
    youtube.captions().insert(
        part="snippet",
        body={
            "snippet": {
                "videoId": video_id,
                "language": "en",
                "name": "English",
                "isDraft": False,
            }
        },
        media_body=media,
    ).execute()
    print("Captions uploaded.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Upload video to YouTube")
    parser.add_argument("video", nargs="?", help="Path to MP4 file (omit with --video-id to add captions only)")
    parser.add_argument("--title", help="Video title (required unless --video-id is used)")
    parser.add_argument("--srt", help="SRT subtitle file (default: <video>.srt next to the video)")
    parser.add_argument("--privacy", default="public", choices=["unlisted", "private", "public"])
    parser.add_argument("--thumbnail", help="Thumbnail image (default: thumbnail.png next to the video; requires verified YouTube account)")
    parser.add_argument("--video-id", help="Existing YouTube video ID - skip upload and add captions only")
    parser.add_argument("--secrets", default=str(HERE / ".client_secrets.json"))
    parser.add_argument("--token", default=str(HERE / ".youtube_token.json"))
    args = parser.parse_args()

    secrets_path = Path(args.secrets)
    if not secrets_path.exists():
        print(f"Error: {secrets_path} not found", file=sys.stderr)
        sys.exit(1)

    # Resolve and validate the thumbnail and subtitle files BEFORE uploading anything.
    # With a new upload they default to files next to the video; with --video-id only
    # explicitly given files are used.
    srt_path = Path(args.srt) if args.srt else None
    thumbnail_path = Path(args.thumbnail) if args.thumbnail else None
    if not args.video_id and args.video:
        video_p = Path(args.video)
        srt_path = srt_path or video_p.with_suffix(".srt")
        thumbnail_path = thumbnail_path or video_p.with_name("thumbnail.png")

    missing = [str(f) for f in (srt_path, thumbnail_path) if f is not None and not f.exists()]
    if missing:
        print("Error: required file(s) not found: " + ", ".join(missing), file=sys.stderr)
        sys.exit(1)
    if thumbnail_path is not None and thumbnail_path.stat().st_size > MAX_THUMBNAIL_BYTES:
        print(f"Error: {thumbnail_path} is over 2 MB, YouTube will reject it", file=sys.stderr)
        sys.exit(1)

    creds = get_credentials(secrets_path, Path(args.token))
    youtube = build("youtube", "v3", credentials=creds)

    if args.video_id:
        video_id = args.video_id
        print(f"Skipping upload - using existing video ID: {video_id}")
    else:
        if not args.video:
            print("Error: provide a video path or --video-id", file=sys.stderr)
            sys.exit(1)
        video_path = Path(args.video)
        if not video_path.exists():
            print(f"Error: {video_path} not found", file=sys.stderr)
            sys.exit(1)
        title = args.title or read_mp4_title(video_path)
        if not title:
            print("Error: no --title given and no title in MP4 metadata", file=sys.stderr)
            sys.exit(1)
        print(f"Title: {title}")
        video_id = upload_video(youtube, video_path, title, args.privacy)

    if thumbnail_path is not None:
        upload_thumbnail(youtube, video_id, thumbnail_path)

    if srt_path is not None:
        # YouTube needs a moment before accepting caption uploads
        time.sleep(3)
        upload_captions(youtube, video_id, srt_path)

    print(f"\nDone. Video ID: {video_id}")
    print(f"Studio: https://studio.youtube.com/video/{video_id}/edit")


if __name__ == "__main__":
    main()
