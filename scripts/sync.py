import json, os, re, urllib.request, urllib.parse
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
            headers={
                "apikey": SB_KEY,
                "Accept": "application/json",
            },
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

rows = fetch_all_videos()
long_videos = []
shorts_videos = []

for r in rows:
    is_s = bool(r.get("is_short"))
    r["is_short"] = is_s
    if is_s:
        shorts_videos.append(r)
    else:
        long_videos.append(r)

# 1. latest.json (Long videos) & shorts.json (Vertical Shorts)
write_json(os.path.join(OUT_DIR, "latest.json"), long_videos[:50])
write_json(os.path.join(OUT_DIR, "shorts.json"), shorts_videos[:100])

# 2. Category shards (Long videos)
by_cat = {}
for v in long_videos:
    cat = (v.get("main_category") or "General").strip()
    by_cat.setdefault(cat, []).append(v)

# Clean old cat files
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

# 3. Playlists grouped by main_category + sub_category (Long videos)
pl_map = {}
for v in long_videos:
    m = (v.get("main_category") or "General").strip()
    s = (v.get("sub_category") or "").strip()
    if not s:
        continue
    norm_sub = re.sub(r"\s+", " ", s).strip()
    key = f"{m}::{norm_sub.lower()}"
    if key not in pl_map:
        pl_map[key] = {
            "id": slugify(f"{m}-{norm_sub}"),
            "title": f"{norm_sub} ({m})",
            "main_category": m,
            "sub_category": norm_sub,
            "items": [],
        }
    pl_map[key]["items"].append(v)

playlists = sorted(pl_map.values(), key=lambda x: -len(x["items"]))
write_json(os.path.join(OUT_DIR, "playlists.json"), playlists)

# 4. Compact search_index.json (Both Long + Shorts)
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
write_json(os.path.join(OUT_DIR, "search_index.json"), search_idx)

# 5. meta.json
meta = {
    "updated_at": datetime.now(timezone.utc).isoformat(),
    "total_videos": len(long_videos),
    "total_shorts": len(shorts_videos),
    "categories": categories_meta,
}
write_json(os.path.join(OUT_DIR, "meta.json"), meta)
print(f"Synced {len(long_videos)} videos, {len(shorts_videos)} shorts, {len(categories_meta)} categories.")
