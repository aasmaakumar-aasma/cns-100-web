import json
import os
import urllib.request
from datetime import datetime, timezone

FB_URL = os.environ["FIREBASE_DB_URL"].rstrip("/")
FB_SEC = os.environ["FIREBASE_DB_SECRET"]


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


def main():
    ads_raw = fb_get("ads") or {}
    settings_raw = fb_get("settings") or {}

    ca_list = []
    ca_raw = ads_raw.get("ca") or {}
    if isinstance(ca_raw, dict):
        for ad_id, item in ca_raw.items():
            if isinstance(item, dict) and item.get("active", True):
                entry = dict(item)
                entry["id"] = ad_id
                ca_list.append(entry)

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

    print(f"Synced ads.json: {len(ca_list)} CA, {len(sa_list)} SA, sa_enabled={payload['sa_config']['enabled']}")

    try:
        purge_url = "https://purge.jsdelivr.net/gh/aasmaakumar-aasma/cns-100-web@main/data/ads.json"
        urllib.request.urlopen(urllib.request.Request(purge_url, headers={"User-Agent": "cns-ads-sync"}), timeout=15)
        print("Purged jsDelivr cache for data/ads.json")
    except Exception as e:
        print(f"Purge warning (non-fatal): {e}")


if __name__ == "__main__":
    main()
