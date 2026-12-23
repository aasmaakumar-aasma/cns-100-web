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

def main():
    ads_raw = fb_get("ads") or {}
    settings_raw = fb_get("settings") or {}

    ca_list = []
    for ad_id, item in (ads_raw.get("ca") or {}).items():
        if isinstance(item, dict) and item.get("active", True):
            entry = dict(item)
            entry["id"] = ad_id
            ca_list.append(entry)

    sa_list = []
    for ad_id, item in (ads_raw.get("sa") or {}).items():
        if isinstance(item, dict) and item.get("active", True):
            entry = dict(item)
            entry["id"] = ad_id
            sa_list.append(entry)

    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "ca": ca_list,
        "sa": sa_list,
        "settings": {
            "pdf_upload": bool(settings_raw.get("pdf_upload", True)),
            "video_upload": bool(settings_raw.get("video_upload", True)),
            "pdf_domain": settings_raw.get("pdf_domain", ""),
            "video_domain": settings_raw.get("video_domain", "https://aasmaplay.blogspot.com")
        }
    }

    os.makedirs("data", exist_ok=True)
    with open("data/ads.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))

    print(f"Synced ads.json: {len(ca_list)} CA, {len(sa_list)} SA")

    try:
        purge_url = "https://purge.jsdelivr.net/gh/aasmaakumar-aasma/cns-100-web@main/data/ads.json"
        urllib.request.urlopen(urllib.request.Request(purge_url, headers={"User-Agent": "cns-ads-sync"}), timeout=15)
        print("Purged jsDelivr cache for data/ads.json")
    except Exception as e:
        print(f"Purge warning (non-fatal): {e}")

if __name__ == "__main__":
    main()
