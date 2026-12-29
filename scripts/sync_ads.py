import base64
import json
import os
import re
import urllib.request
from datetime import datetime, timezone

FB_URL = os.environ["FIREBASE_DB_URL"].rstrip("/")
FB_SEC = os.environ["FIREBASE_DB_SECRET"]
REPO_CDN = "https://cdn.jsdelivr.net/gh/aasmaakumar-aasma/cns-100-web@main/data/ads_img"
IMG_DIR = "data/ads_img"
VID_EXTS = (".mp4", ".webm", ".mov", ".m3u8", ".mkv")

def fb_get(path):
    url = f"{FB_URL}/{path}.json?auth={FB_SEC}"
    req = urllib.request.Request(url, headers={"User-Agent": "cns-ads-sync"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = resp.read().decode("utf-8")
        return json.loads(data) if data and data != "null" else {}

def safe_int(val, default):
    try:
        return int(val)
    except Exception:
        return default

def safe_name(ad_id):
    return re.sub(r"[^a-zA-Z0-9_-]", "_", str(ad_id))[:64]

def is_video_ad(item):
    t = str(item.get("media_type") or item.get("type") or item.get("ad_type") or "").lower()
    if t in ("video", "mp4", "youtube", "yt", "short_video"):
        return True
    for k in ("video_url", "yt_url", "yt_video_id"):
        if item.get(k):
            return True
    src = str(item.get("media_url") or item.get("image_url") or item.get("url") or "").lower()
    if any(ext in src.split("?")[0] for ext in VID_EXTS):
        return True
    if "youtube.com/" in src or "youtu.be/" in src:
        return True
    return False

def save_webp_image(ad_id, item):
    fname = safe_name(ad_id) + ".webp"
    fpath = os.path.join(IMG_DIR, fname)
    cdn_url = f"{REPO_CDN}/{fname}"
    raw_src = str(item.get("image_data") or item.get("img_data") or item.get("image_url") or item.get("media_url") or "").strip()
    if not raw_src:
        return None, None
    if raw_src.startswith("data:image/"):
        b64 = raw_src.split(",", 1)[1] if "," in raw_src else raw_src
        blob = base64.b64decode(b64)
        with open(fpath, "wb") as f:
            f.write(blob)
        return fname, cdn_url
    if raw_src.startswith(REPO_CDN + "/"):
        return os.path.basename(raw_src.split("?")[0]), raw_src.split("?")[0]
    if raw_src.startswith("http://") or raw_src.startswith("https://"):
        if os.path.exists(fpath) and os.path.getsize(fpath) > 0:
            return fname, cdn_url
        try:
            req = urllib.request.Request(raw_src, headers={"User-Agent": "cns-ads-sync"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                blob = resp.read()
            if blob:
                with open(fpath, "wb") as f:
                    f.write(blob)
                return fname, cdn_url
        except Exception as e:
            print(f"Image fetch warning for {ad_id}: {e}")
            return None, raw_src
    return None, None

def purge_cdn(rel_path):
    try:
        u = f"https://purge.jsdelivr.net/gh/aasmaakumar-aasma/cns-100-web@main/{rel_path}"
        urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "cns-ads-sync"}), timeout=15)
        print(f"Purged jsDelivr: {rel_path}")
    except Exception as e:
        print(f"Purge warning ({rel_path}): {e}")

def main():
    os.makedirs(IMG_DIR, exist_ok=True)
    ads_raw = fb_get("ads") or {}
    settings_raw = fb_get("settings") or {}

    ca_list = []
    active_files = set()
    ca_raw = ads_raw.get("ca") or {}
    if isinstance(ca_raw, dict):
        for ad_id, item in ca_raw.items():
            if not isinstance(item, dict) or not item.get("active", True):
                continue
            if is_video_ad(item):
                continue
            fname, final_url = save_webp_image(ad_id, item)
            if not final_url:
                continue
            if fname:
                active_files.add(fname)
            ratio_raw = str(item.get("ratio") or item.get("aspect") or item.get("placement") or item.get("slot") or "").lower()
            is_shorts = ("9:16" in ratio_raw) or ("short" in ratio_raw)
            entry = {
                k: v for k, v in item.items()
                if k not in ("image_data", "img_data", "video_url", "yt_url", "yt_video_id")
            }
            entry["id"] = ad_id
            entry["media_type"] = "image"
            _ver = str(item.get("updated_at") or item.get("created_at") or (int(os.path.getmtime(os.path.join(IMG_DIR, fname))) if fname and os.path.exists(os.path.join(IMG_DIR, fname)) else ""))
            entry["image_url"] = f"{final_url}?v={_ver}" if (fname and _ver and "?" not in final_url) else final_url
            entry["ratio"] = "9:16" if is_shorts else "16:9"
            entry["placement"] = "shorts" if is_shorts else "all_except_shorts"
            ca_list.append(entry)

    # Auto-cleanup inactive/removed ad images
    removed = 0
    for existing in os.listdir(IMG_DIR):
        p = os.path.join(IMG_DIR, existing)
        if os.path.isfile(p) and existing not in active_files:
            os.remove(p)
            removed += 1

    sa_list = []
    sa_raw = ads_raw.get("sa") or {}
    if isinstance(sa_raw, dict):
        for ad_id, item in sa_raw.items():
            if isinstance(item, dict) and item.get("active", True):
                entry = dict(item)
                entry["id"] = ad_id
                sa_list.append(entry)

    sa_cfg_raw = settings_raw.get("sa_config") or ads_raw.get("sa_config") or {}
    if not isinstance(sa_cfg_raw, dict):
        sa_cfg_raw = {}

    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "ca": ca_list,
        "sa": sa_list,
        "sa_config": {
            "enabled": bool(sa_cfg_raw.get("enabled", False)),
            "bonus_videos": safe_int(sa_cfg_raw.get("bonus_videos", 1), 1),
            "unlock_hours": safe_int(sa_cfg_raw.get("unlock_hours", 24), 24),
            "tasks_per_unlock": safe_int(sa_cfg_raw.get("tasks_per_unlock", 1), 1),
        },
        "settings": {
            "pdf_upload": bool(settings_raw.get("pdf_upload", True)),
            "video_upload": bool(settings_raw.get("video_upload", True)),
            "pdf_domain": settings_raw.get("pdf_domain", ""),
            "video_domain": settings_raw.get("video_domain", "https://aasmaplay.blogspot.com"),
        },
    }

    os.makedirs("data", exist_ok=True)
    with open("data/ads.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))

    print(f"Synced ads.json: {len(ca_list)} Image CA, {len(sa_list)} SA, cleaned {removed} old imgs")
    purge_cdn("data/ads.json")
    for fn in active_files:
        purge_cdn(f"data/ads_img/{fn}")

if __name__ == "__main__":
    main()
