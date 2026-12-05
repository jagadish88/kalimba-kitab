"""Upload a video, or update an uploaded one, through the YouTube Data API v3.

A <version>_youtube.txt file gives the title (the line after TITLE) and the description
(everything after DESCRIPTION); its hashtags also become the video's tags.

  # existing video: set title, description, tags and thumbnail
  python scripts/youtube/youtube_api.py update VIDEO_ID --text X_youtube.txt --thumbnail X_thumbnail.png

  # new video (unlisted by default), then the same details
  python scripts/youtube/youtube_api.py upload X.mp4 --text X_youtube.txt --thumbnail X_thumbnail.png

  # your recent uploads (id, privacy, title) to find a VIDEO_ID
  python scripts/youtube/youtube_api.py list

One-time setup: a Google Cloud project with YouTube Data API v3 enabled and an OAuth client
ID of type "Desktop app"; save its JSON as .secrets/youtube_client.json. The first run opens a
browser to sign in; the token is kept in .secrets/youtube_token.json (both git-ignored).
"""
import argparse
import os
import re
import sys

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SECRETS = os.path.join(ROOT, ".secrets")
CLIENT = os.path.join(SECRETS, "youtube_client.json")
TOKEN = os.path.join(SECRETS, "youtube_token.json")
SCOPES = ["https://www.googleapis.com/auth/youtube"]
MUSIC = "10"  # YouTube category: Music


def service():
    creds = Credentials.from_authorized_user_file(TOKEN, SCOPES) if os.path.exists(TOKEN) else None
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists(CLIENT):
                sys.exit(f"missing {CLIENT}: download the OAuth client JSON (Desktop app) there")
            creds = InstalledAppFlow.from_client_secrets_file(CLIENT, SCOPES).run_local_server(port=0)
        os.makedirs(SECRETS, exist_ok=True)
        with open(TOKEN, "w") as f:
            f.write(creds.to_json())
    return build("youtube", "v3", credentials=creds)


def read_text(path):
    """(title, description, tags) from a <version>_youtube.txt file."""
    lines = open(path, encoding="utf-8").read().splitlines()
    title = lines[lines.index("TITLE") + 1].strip()
    desc = "\n".join(lines[lines.index("DESCRIPTION") + 1:]).strip()
    tags = re.findall(r"#(\w+)", desc)
    if len(title) > 100:
        sys.exit(f"title is {len(title)} characters; YouTube allows 100")
    return title, desc, tags


def set_details(yt, vid, text, privacy=None):
    title, desc, tags = read_text(text)
    cur = yt.videos().list(part="snippet,status", id=vid).execute()["items"]
    if not cur:
        sys.exit(f"no video {vid} on this channel")
    snip = cur[0]["snippet"]
    body = {"id": vid, "snippet": {"title": title, "description": desc, "tags": tags,
                                   "categoryId": snip.get("categoryId", MUSIC)}}
    parts = "snippet"
    if privacy:
        body["status"] = dict(cur[0]["status"], privacyStatus=privacy)
        parts += ",status"
    yt.videos().update(part=parts, body=body).execute()
    print(f"{vid}: title, description and {len(tags)} tags set")


def set_thumbnail(yt, vid, png):
    yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(png)).execute()
    print(f"{vid}: thumbnail set from {os.path.basename(png)}")


def upload(yt, mp4, text, privacy):
    title, desc, tags = read_text(text)
    body = {"snippet": {"title": title, "description": desc, "tags": tags, "categoryId": MUSIC},
            "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}}
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(mp4, chunksize=8 << 20, resumable=True))
    resp = None
    while resp is None:
        status, resp = req.next_chunk()
        if status:
            print(f"  uploaded {status.progress() * 100:.0f}%")
    print(f"uploaded {resp['id']} ({privacy}): https://youtu.be/{resp['id']}")
    return resp["id"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    u = sub.add_parser("update", help="set title/description/tags/thumbnail of an uploaded video")
    u.add_argument("video_id")
    u.add_argument("--privacy", choices=["private", "unlisted", "public"], help="also change visibility")
    n = sub.add_parser("upload", help="upload a new video")
    n.add_argument("mp4")
    n.add_argument("--privacy", choices=["private", "unlisted", "public"], default="unlisted")
    for p in (u, n):
        p.add_argument("--text", required=True, help="<version>_youtube.txt")
        p.add_argument("--thumbnail", help="thumbnail image (max 2 MB)")
    sub.add_parser("list", help="recent uploads: id, privacy, title")
    a = ap.parse_args()

    yt = service()
    if a.cmd == "list":
        ch = yt.channels().list(part="contentDetails", mine=True).execute()["items"][0]
        pl = ch["contentDetails"]["relatedPlaylists"]["uploads"]
        items = yt.playlistItems().list(part="contentDetails", playlistId=pl, maxResults=15).execute()["items"]
        ids = [i["contentDetails"]["videoId"] for i in items]
        for v in yt.videos().list(part="snippet,status", id=",".join(ids)).execute()["items"]:
            print(f"{v['id']}  {v['status']['privacyStatus']:9}  {v['snippet']['title']}")
        return
    if a.cmd == "upload":
        vid = upload(yt, a.mp4, a.text, a.privacy)
    else:
        vid = a.video_id
        set_details(yt, vid, a.text, a.privacy)
    if a.thumbnail:
        set_thumbnail(yt, vid, a.thumbnail)


if __name__ == "__main__":
    main()
