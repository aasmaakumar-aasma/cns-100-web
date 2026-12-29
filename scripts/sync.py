import json, os, re, urllib.request
from datetime import datetime, timezone

SB_URL = os.environ["SUPABASE_URL"].rstrip("/")
SB_KEY = os.environ.get("SUPABASE_SERVICE_KEY") or os.environ.get("SUPABASE_KEY")
if not SB_KEY:
    raise SystemExit("Missing SUPABASE_SERVICE_KEY")

OUT_DIR = "data"
CAT_DIR = os.path.join(OUT_DIR, "cat")
os.makedirs(CAT_DIR, exist_ok=True)

def slugify(text):
    s = re.sub(r"[\s&/]+", "-", str(text or "general").strip().lower())
    s = re.sub(r"[^a-z0-9\-]", "", s)
    return s.strip("-") or "general"

def fetch_all_videos():
    all_rows = []
    offset = 0
    step = 1000
    while True:
        url = (
            f"{SB_URL}/rest/v1/videos"
            f"?select=*"
            f"&order=created_at.desc&limit={step}&offset={offset}"
        )
        req = urllib.request.Request(
            url,
            headers={"apikey": SB_KEY, "Accept": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            batch = json.loads(resp.read().decode("utf-8"))
        if not batch:
            break
        all_rows.extend(batch)
        if len(batch) < step:
            break
        offset += step
    return all_rows

def write_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))

def fetch_byo_firebase_videos():
    fb_url = os.environ.get("FIREBASE_DB_URL", "https://aasma-20-default-rtdb.asia-southeast1.firebasedatabase.app").rstrip("/")
    fb_sec = os.environ.get("FIREBASE_DB_SECRET", "").strip()
    if not fb_sec:
        return []
    import urllib.request
    extra = []
    try:
        req = urllib.request.urlopen(fb_url + "/byo_dbs.json?auth=" + fb_sec, timeout=15)
        dbs = json.loads(req.read().decode("utf-8")) or {}
    except Exception as e:
        print("BYO registry fetch skipped:", e)
        return []
    try:
        rc = urllib.request.urlopen(fb_url + "/creators.json?auth=" + fb_sec, timeout=12)
        all_cr = json.loads(rc.read().decode("utf-8")) or {}
    except Exception:
        all_cr = {}
    for ch_code, cfg in dbs.items():
        if isinstance(cfg, dict) and cfg.get("uid"):
            c2_rec = all_cr.get(str(cfg.get("uid")) + "_c2")
            if isinstance(c2_rec, dict) and c2_rec.get("status") in ("blocked", "hidden", "deleted"):
                continue
        if not isinstance(cfg, dict) or cfg.get("status") != "active":
            continue
        u_url = (cfg.get("fb_url") or "").rstrip("/")
        u_sec = (cfg.get("fb_secret") or "").strip()
        if not u_url or not u_sec:
            continue
        try:
            r2 = urllib.request.urlopen(u_url + "/videos.json?auth=" + u_sec, timeout=12)
            vmap = json.loads(r2.read().decode("utf-8")) or {}
            for vid_id, v in vmap.items():
                if not isinstance(v, dict) or not v.get("yt_video_id"):
                    continue
                extra.append({
                    "id": v.get("yt_video_id"),
                    "yt_video_id": v.get("yt_video_id"),
                    "title": v.get("title") or "Untitled",
                    "category": v.get("category") or cfg.get("category") or "General",
                    "channel_name": v.get("channel_name") or cfg.get("channel_title") or ch_code,
                    "creator_code": v.get("channel_code") or ch_code,
                    "playlist": v.get("playlist") or "",
                    "is_short": bool(v.get("is_short", False)),
                    "tg_channel_username": v.get("tg_channel_username") or cfg.get("tg_channel_username") or "",
                    "tg_msg_id": v.get("tg_msg_id") or 0,
                    "created_at": v.get("created_at") or "",
                    "source": "byo_firebase"
                })
        except Exception as e:
            print("BYO creator sync skipped for", ch_code, ":", e)
    return extra

rows = fetch_all_videos()
_byo_rows = fetch_byo_firebase_videos()
if _byo_rows:
    _seen = set(str(r.get("yt_video_id", "")) for r in rows)
    for _br in _byo_rows:
        if str(_br.get("yt_video_id", "")) not in _seen:
            rows.append(_br)
            _seen.add(str(_br.get("yt_video_id", "")))
    rows.sort(key=lambda x: str(x.get("created_at") or ""), reverse=True)
    print("Merged BYO-Firebase videos:", len(_byo_rows))
long_videos = []
shorts_videos = []

for r in rows:
    title_str = str(r.get("title") or "")
    is_s = bool(r.get("is_short")) or bool(re.search(r"#shorts?\b", title_str, re.I))
    r["is_short"] = is_s
    if is_s:
        shorts_videos.append(r)
    else:
        long_videos.append(r)

write_json(os.path.join(OUT_DIR, "latest.json"), long_videos[:50])
write_json(os.path.join(OUT_DIR, "shorts.json"), shorts_videos[:100])

by_cat = {}
for v in long_videos:
    cat = (v.get("main_category") or "General").strip()
    by_cat.setdefault(cat, []).append(v)

for fn in os.listdir(CAT_DIR):
    if fn.endswith(".json"):
        os.remove(os.path.join(CAT_DIR, fn))

categories_meta = []
PAGE_SIZE = 20
for cat, items in sorted(by_cat.items(), key=lambda x: (-len(x[1]), x[0].lower())):
    sl = slugify(cat)
    pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
    for p in range(1, pages + 1):
        chunk = items[(p - 1) * PAGE_SIZE : p * PAGE_SIZE]
        write_json(os.path.join(CAT_DIR, f"{sl}_p{p}.json"), chunk)
    categories_meta.append({"name": cat, "slug": sl, "count": len(items), "pages": pages})

# Creator-Isolated Optional Playlists (strictly >= 2 videos, never mixes creators)
pl_map = {}
for v in long_videos:
    raw_pl = str(v.get("playlist_name") or "").strip()
    if not raw_pl:
        continue
    norm_pl = re.sub(r"\s+", " ", raw_pl).strip()
    cid = str(v.get("creator_tg_id") or "cns").strip()
    m = (v.get("main_category") or "General").strip()
    key = f"{cid}::{norm_pl.lower()}"
    if key not in pl_map:
        pl_map[key] = {
            "id": slugify(f"{cid}-{norm_pl}"),
            "title": norm_pl,
            "main_category": m,
            "creator_name": (v.get("creator_name") or "Aasma Play").strip(),
            "items": [],
        }
    pl_map[key]["items"].append(v)

playlists = sorted(
    [p for p in pl_map.values() if len(p["items"]) >= 2],
    key=lambda x: -len(x["items"]),
)
write_json(os.path.join(OUT_DIR, "playlists.json"), playlists)

search_idx = [
    [
        v.get("yt_video_id", ""),
        v.get("title", ""),
        v.get("main_category", ""),
        v.get("sub_category", ""),
        v.get("pdf_url", "") or "",
        1 if v.get("is_short") else 0,
    ]
    for v in rows
]
_sidx_p = os.path.join(OUT_DIR, "search_index.json")
_meta_p = os.path.join(OUT_DIR, "meta.json")
_old_sidx = open(_sidx_p, "r", encoding="utf-8").read() if os.path.exists(_sidx_p) else ""
_old_meta = json.load(open(_meta_p, "r", encoding="utf-8")) if os.path.exists(_meta_p) else {}
write_json(_sidx_p, search_idx)
_new_sidx = open(_sidx_p, "r", encoding="utf-8").read()
_same_counts = (
    _old_meta.get("total_videos") == len(long_videos)
    and _old_meta.get("total_shorts") == len(shorts_videos)
    and _old_meta.get("total_playlists") == len(playlists)
    and _old_meta.get("categories") == categories_meta
)
_ts = _old_meta.get("updated_at") if (_same_counts and _old_sidx == _new_sidx and _old_meta.get("updated_at")) else datetime.now(timezone.utc).isoformat()
meta = {
    "updated_at": _ts,
    "total_videos": len(long_videos),
    "total_shorts": len(shorts_videos),
    "total_playlists": len(playlists),
    "categories": categories_meta,
}
write_json(_meta_p, meta)
print(f"Synced {len(long_videos)} videos, {len(shorts_videos)} shorts, {len(playlists)} playlists.")
