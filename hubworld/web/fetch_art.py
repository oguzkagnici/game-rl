"""Fetch the card images for the starter decks and shrink them for the page.

    python web/fetch_art.py cards_api.json [raw_dir]

cards_api.json is the card list as served by Aidalon Online (/api/cards), which carries an image address per
card.  Writes web/art/<card number>.webp and web/art/back.webp.  The artwork is not part of this repository
(web/art/ is git-ignored); it may only be used with the permission of its owners.
"""
import io
import json
import os
import sys
import time
import urllib.request

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from hub.engine import CARDS, DECKS

W, H, Q = 320, 448, 72


def get(url, path):
    if not os.path.exists(path):
        req = urllib.request.Request(url, headers={"User-Agent": "card-art-fetch"})
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read()
        open(path, "wb").write(data)
        time.sleep(0.4)
    return path


def shrink(src, dst):
    im = Image.open(src).convert("RGB").resize((W, H), Image.LANCZOS)
    im.save(dst, "WEBP", quality=Q, method=6)


def main(api, raw):
    os.makedirs(raw, exist_ok=True)
    os.makedirs(f"{HERE}/art", exist_ok=True)
    url = {c["id"]: c["image_url"] for c in json.load(open(api))["cards"] if c.get("image_url")}
    for n in sorted({int(c) for d in DECKS for c in d}):
        cid = CARDS[n]["id"]
        shrink(get(url[cid], f"{raw}/{cid}.png"), f"{HERE}/art/{n}.webp")
    shrink(get("https://aidalononline.com/assets/card-back.webp", f"{raw}/back.webp"), f"{HERE}/art/back.webp")
    print(len(os.listdir(f"{HERE}/art")), "images,", sum(os.path.getsize(f"{HERE}/art/{f}") for f in os.listdir(f"{HERE}/art")) // 1024, "KB")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else f"{HERE}/art_raw")
