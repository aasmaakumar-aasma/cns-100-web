import os, json, re, urllib.request
from datetime import datetime, timezone

SB_URL = os.environ["SUPABASE_URL"].rstrip("/")
SB_KEY = os.environ["SUPABASE_KEY"]

def fetch_all_videos():
    all_rows, start, step = [], 0, 1000
    while True:
        url = f"{SB_URL}/rest/v1/videos?select=id,yt_video_id,title,yt_embed_url,thumbnail_url,pdf_url,main_category,sub_category,creator_name,created_at&order=created_at.desc"
        req = urllib.request.Request(url, headers={
            "apikey": SB_KEY,
            "Authorization": f"Bearer {SB_KEY}",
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

    with open("data/latest.json", "w") as f:
        json.dump(videos[:50], f, ensure_ascii=False, separators=(",", ":"))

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

    search_idx = [[v["yt_video_id"], v["title"], v["main_category"], v.get("sub_category",""), v.get("pdf_url","")] for v in videos]
    with open("data/search_index.json", "w") as f:
        json.dump(search_idx, f, ensure_ascii=False, separators=(",", ":"))

    meta = {
        "total_videos": len(videos),
        "categories": cat_meta,
        "updated_at": datetime.now(timezone.utc).isoformat()
    }
    with open("data/meta.json", "w") as f:
        json.dump(meta, f, ensure_ascii=False, separators=(",", ":"))

    print(f"Synced {len(videos)} videos across {len(cat_meta)} categories.")

if __name__ == "__main__":
    main()
