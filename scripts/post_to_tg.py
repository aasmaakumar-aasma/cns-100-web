import html
import json
import os
import urllib.request
from pathlib import Path

BOT_TOKEN = os.environ.get("BOT1_TOKEN", "").strip()
FB_URL = os.environ.get("FIREBASE_DB_URL", "").rstrip("/")
FB_SEC = os.environ.get("FIREBASE_DB_SECRET", "").strip()
SITE_URL = "https://aasmaplay.blogspot.com"

POSTED_FILE = Path("data/tg_posted.json")
LATEST_FILE = Path("data/latest.json")
SHORTS_FILE = Path("data/shorts.json")


def load_json(path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def fb_get(path):
    if not FB_URL or not FB_SEC:
        return {}
    url = f"{FB_URL}/{path}.json?auth={FB_SEC}"
    req = urllib.request.Request(url, headers={"User-Agent": "cns-tg-poster"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            txt = r.read().decode("utf-8")
            return json.loads(txt) if txt and txt != "null" else {}
    except Exception:
        return {}


def tg_post(method, payload):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", "User-Agent": "cns-tg-poster"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            res = json.loads(r.read().decode("utf-8"))
            return bool(res.get("ok"))
    except Exception as e:
        print(f"TG {method} warning: {e}")
        return False


def main():
    if not BOT_TOKEN:
        print("BOT1_TOKEN missing; skipping Telegram auto-post.")
        return

    long_vids = load_json(LATEST_FILE, [])
    short_vids = load_json(SHORTS_FILE, [])
    all_vids = (long_vids if isinstance(long_vids, list) else []) + (
        short_vids if isinstance(short_vids, list) else []
    )

    if not POSTED_FILE.exists():
        seed_ids = [v.get("yt_video_id") for v in all_vids if isinstance(v, dict) and v.get("yt_video_id")]
        POSTED_FILE.write_text(json.dumps(seed_ids, separators=(",", ":")), encoding="utf-8")
        print(f"Seeded tg_posted.json with {len(seed_ids)} existing videos (no old spam).")
        return

    posted_list = load_json(POSTED_FILE, [])
    posted_set = set(posted_list if isinstance(posted_list, list) else [])

    new_vids = [
        v for v in all_vids
        if isinstance(v, dict) and v.get("yt_video_id") and v.get("yt_video_id") not in posted_set
    ]
    if not new_vids:
        print("No new videos to post to Telegram.")
        return

    creators = fb_get("creators") or {}
    posted_now = 0

    for v in new_vids[:15]:
        vid = str(v.get("yt_video_id", "")).strip()
        if not vid:
            continue
        is_short = bool(v.get("is_short"))
        title = html.escape(str(v.get("title") or "New Video").strip())
        mcat = html.escape(str(v.get("main_category") or "Education").strip())
        scat = html.escape(str(v.get("sub_category") or "").strip())
        cat_line = f"{mcat} • {scat}" if scat else mcat
        watch_url = f"{SITE_URL}/?s={vid}" if is_short else f"{SITE_URL}/?v={vid}"
        thumb_url = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"

        cid = str(v.get("creator_tg_id") or "").strip()
        creator_obj = creators.get(cid) if isinstance(creators, dict) and cid else {}
        if not isinstance(creator_obj, dict):
            creator_obj = {}
        ch_id = v.get("tg_channel_id") or creator_obj.get("tg_channel_id")

        if ch_id:
            caption = (
                f"🎬 <b>{title}</b>\n\n"
                f"📚 {cat_line}\n"
                f"✨ Watch on Aasma Play (Free Notes &amp; Clean Player)"
            )
            ok = tg_post(
                "sendPhoto",
                {
                    "chat_id": str(ch_id),
                    "photo": thumb_url,
                    "caption": caption,
                    "parse_mode": "HTML",
                    "reply_markup": {
                        "inline_keyboard": [[{"text": "▶️ Watch on Aasma Play", "url": watch_url}]]
                    },
                },
            )
            if ok:
                posted_now += 1

        if cid:
            pdf_url = str(v.get("pdf_url") or "").strip()
            pdf_line = f"\n📄 Free PDF: {pdf_url}" if pdf_url else ""
            dm_text = (
                f"✅ <b>आपका वीडियो Aasma Play पर LIVE हो गया है!</b>\n\n"
                f"नीचे का मैसेज WhatsApp / Telegram पर शेयर करें:\n\n"
                f"🎬 {title}\n"
                f"▶️ Watch Now: {watch_url}{pdf_line}\n"
                f"#CNS100 #AasmaPlay"
            )
            tg_post("sendMessage", {"chat_id": cid, "text": dm_text, "parse_mode": "HTML"})

        posted_set.add(vid)

    POSTED_FILE.write_text(json.dumps(list(posted_set)[-5000:], separators=(",", ":")), encoding="utf-8")
    print(f"Auto-posted {posted_now} new video cards to Telegram.")


if __name__ == "__main__":
    main()
