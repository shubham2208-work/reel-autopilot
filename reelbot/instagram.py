"""Post a Reel with the official (free) Instagram Graph API using a direct resumable upload,
so the video never needs to be hosted on a public URL.

Default host is graph.instagram.com ("Instagram API with Instagram Login", no Facebook Page needed).
Set IG_GRAPH_HOST=graph.facebook.com if you use the Facebook-Login flavour instead.
"""
import os
import time

import requests

API_VER = os.environ.get("IG_API_VERSION", "v23.0")


def _host():
    return os.environ.get("IG_GRAPH_HOST", "graph.instagram.com")


def _check(r: requests.Response) -> dict:
    try:
        data = r.json()
    except ValueError:
        r.raise_for_status()
        raise
    if r.status_code >= 400 or "error" in data:
        raise RuntimeError(f"Instagram API error {r.status_code}: {data}")
    return data


def post_reel(video_path: str, caption: str, user_id: str, token: str) -> dict:
    base = f"https://{_host()}/{API_VER}"
    # 1) create a resumable REELS container
    c = _check(requests.post(f"{base}/{user_id}/media", timeout=60, data={
        "media_type": "REELS", "upload_type": "resumable", "caption": caption[:2200],
        "share_to_feed": "true", "thumb_offset": "1000", "access_token": token}))
    cid = c["id"]
    upload_uri = c.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{API_VER}/{cid}"
    print(f"[ig] container {cid}")

    # 2) upload the bytes
    size = os.path.getsize(video_path)
    with open(video_path, "rb") as f:
        _check(requests.post(upload_uri, data=f, timeout=600, headers={
            "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size)}))
    print(f"[ig] uploaded {size / 1e6:.1f} MB")

    # 3) wait for Instagram to process it
    for _ in range(60):
        st = _check(requests.get(f"{base}/{cid}", timeout=60,
                                 params={"fields": "status_code,status", "access_token": token}))
        code = st.get("status_code")
        print(f"[ig] status {code}")
        if code == "FINISHED":
            break
        if code in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram processing failed: {st}")
        time.sleep(10)
    else:
        raise RuntimeError("Instagram processing timed out")

    # 4) publish
    pub = _check(requests.post(f"{base}/{user_id}/media_publish", timeout=60,
                               data={"creation_id": cid, "access_token": token}))
    link = _check(requests.get(f"{base}/{pub['id']}", timeout=60,
                               params={"fields": "permalink", "access_token": token})).get("permalink")
    print(f"[ig] published {pub['id']} {link or ''}")
    return {"media_id": pub["id"], "permalink": link}


def refresh_token(token: str) -> dict:
    """Long-lived Instagram-Login tokens last 60 days; this returns a fresh 60-day token."""
    return _check(requests.get("https://graph.instagram.com/refresh_access_token", timeout=60, params={
        "grant_type": "ig_refresh_token", "access_token": token}))
