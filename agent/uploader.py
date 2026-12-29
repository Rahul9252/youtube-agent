"""YouTube upload through the official Data API. Use only after your API project passes the audit,
otherwise YouTube locks every uploaded video as private."""
import json
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

from .common import env, log

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube",
]


def _client():
    creds = Credentials.from_authorized_user_info(json.loads(env("YT_TOKEN_JSON")), SCOPES)
    if not creds.valid:
        creds.refresh(Request())
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def upload(video: Path, meta: dict, cfg: dict, thumbnail: Path | None = None,
           kids: bool = False) -> str:
    yt = _client()
    body = {
        "snippet": {
            "title": meta["title"][:100],
            "description": meta["description"][:4900],
            "tags": meta.get("tags", [])[:15],
            "categoryId": str(cfg.get("category_id", "27")),
            "defaultLanguage": "hi",
            "defaultAudioLanguage": "hi",
        },
        "status": {
            "privacyStatus": cfg.get("api_privacy", "public"),
            "selfDeclaredMadeForKids": kids,
            "containsSyntheticMedia": True,  # YouTube's AI/altered-content disclosure
        },
    }
    media = MediaFileUpload(str(video), mimetype="video/mp4", chunksize=8 * 1024 * 1024,
                            resumable=True)
    request = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            log(f"Uploading… {int(status.progress() * 100)}%")
    vid = response["id"]
    log(f"Uploaded: https://youtu.be/{vid}")

    if thumbnail and thumbnail.exists():
        try:  # needs a phone-verified channel
            yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(thumbnail))).execute()
        except HttpError as e:
            log(f"Thumbnail not set (verify your channel phone number): {e}")
    return vid
