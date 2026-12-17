import os, json, re, hashlib, urllib.request
from datetime import datetime, timezone

SB_URL = os.environ["SUPABASE_URL"].rstrip("/")
SB_KEY = os.environ["SUPABASE_KEY"]

def fetch_all_videos():
    all_rows, start, step = [], 0, 1000
    while True:
        url = f"{SB_URL}/rest/v1/videos?select=id,yt_video_id,title,yt_embed_url,thumbnail_url,pdf_url,main_category,sub_category,creator_tg_id,creator_name,created_at&order=created_at.desc"
        req = urllib.request.Request(url, headers={
            "apikey": SB_KEY,
            "Range": f"{start}-{start + step - 1}"
        })
        with urllib.request.urlopen(req, timeout=30) as r:
            rows = json.loads(r.read().decode())
        if not rows:
            break
        all_rows.extend(rows)
        if len(rows) < step:
            break
        start += step
    return all_rows

def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", (s or "other").lower()).strip("-") or "other"

def main():
    videos = fetch_all_videos()
    os.makedirs("data/cat", exist_ok=True)

    # 1. Latest 50 videos
    with open("data/latest.json", "w") as f:
        json.dump(videos[:50], f, ensure_ascii=False, separators=(",", ":"))

    # 2. Category sharded pages (30/page, newest first)
    cats = {}
    for v in videos:
        c = v.get("main_category") or "Other"
        cats.setdefault(c, []).append(v)

    cat_meta = []
    for cname, items in sorted(cats.items()):
        slug = slugify(cname)
        pages = (len(items) + 29) // 30
        for p in range(pages):
            with open(f"data/cat/{slug}_p{p+1}.json", "w") as f:
                json.dump(items[p*30:(p+1)*30], f, ensure_ascii=False, separators=(",", ":"))
        cat_meta.append({"name": cname, "slug": slug, "count": len(items), "pages": pages})

    # 3. Auto-Playlists (Unique Creator + Normalized Sub-Category, min 2 videos, Oldest->Newest)
    pl_groups = {}
    for v in videos:
        sub = (v.get("sub_category") or "").strip()
        if not sub:
            continue
        cid = str(v.get("creator_tg_id") or "0")
        norm_sub = re.sub(r"\s+", " ", sub.lower())
        key = f"{cid}::{norm_sub}"
        pl_groups.setdefault(key, []).append(v)

    playlists = []
    for key, items in pl_groups.items():
        if len(items) < 2:
            continue
        # Sort Oldest First (Lesson 1 -> Lesson 2 -> ...)
        ordered = sorted(items, key=lambda x: x.get("created_at") or "")
        first, latest = ordered[0], ordered[-1]
        sub_label = (latest.get("sub_category") or "").strip()
        cname = (latest.get("creator_name") or "Creator").strip()
        pl_hash = hashlib.md5(key.encode()).hexdigest()[:8]
        playlists.append({
            "id": f"pl-{slugify(sub_label)[:20]}-{pl_hash}",
            "title": f"{sub_label} — {cname}",
            "main_category": latest.get("main_category") or "Other",
            "sub_category": sub_label,
            "creator_name": cname,
            "thumbnail": first.get("thumbnail_url") or latest.get("thumbnail_url") or "",
            "video_count": len(ordered),
            "updated_at": latest.get("created_at") or "",
            "videos": [{
                "yt_video_id": x["yt_video_id"],
                "title": x["title"],
                "thumbnail_url": x.get("thumbnail_url", ""),
                "pdf_url": x.get("pdf_url", ""),
                "created_at": x.get("created_at", "")
            } for x in ordered]
        })

    playlists.sort(key=lambda p: p["updated_at"], reverse=True)
    with open("data/playlists.json", "w") as f:
        json.dump(playlists, f, ensure_ascii=False, separators=(",", ":"))

    # 4. Compact search index
    search_idx = [[v["yt_video_id"], v["title"], v["main_category"], v.get("sub_category",""), v.get("pdf_url","")] for v in videos]
    with open("data/search_index.json", "w") as f:
        json.dump(search_idx, f, ensure_ascii=False, separators=(",", ":"))

    # 5. Meta file
    meta = {
        "total_videos": len(videos),
        "total_playlists": len(playlists),
        "categories": cat_meta,
        "updated_at": datetime.now(timezone.utc).isoformat()
    }
    with open("data/meta.json", "w") as f:
        json.dump(meta, f, ensure_ascii=False, separators=(",", ":"))

    print(f"Synced {len(videos)} videos & {len(playlists)} auto-playlists.")

if __name__ == "__main__":
    main()
