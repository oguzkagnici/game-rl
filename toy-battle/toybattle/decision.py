"""A hosted "decision model" (Clef, Laya, Jev: the SystemOne interface) as a Toy Battle player.

The model is sent the position and the legal moves as one multiple-choice question and answers with a
probability per move.  It has never been trained on this game: everything it knows about Toy Battle is in
the request.  The position can be given as text, as a drawing of the board, or both.

    DECISION_URL        endpoint, e.g. https://host/v1/systemone
    DECISION_KEY_FILE   file holding the API key (never put the key in the repository)
"""
import base64
import io
import json
import os
import time
import urllib.error
import urllib.request

import numpy as np

from .engine import A_BASE, A_DRAW, A_PLACE, A_SKIP, A_TYPE, PHASES
from .terrains import EFFECTS, TERRAINS, TROOPS

STRENGTH = ["joker", "1", "2", "3", "4", "5", "6", "7"]
POWER = [
    "joker: may cover any enemy troop, and any enemy troop may cover it; passes every gate",
    "after placing, draw 2 tiles",
    "after placing, you may place one more troop this turn",
    "after placing, you may destroy the top enemy troop on a neighbouring base",
    "may be placed on any base, without a link to your H.Q.",
    "after placing, a random tile is discarded from the opponent's rack",
    "after placing, draw 1 tile",
    "no effect",
]
SPECIAL = {
    "none": "No special bases",
    "recall": "Special bases: after placing there, you may take another of your top troops from the board back to your rack",
    "gate": "Special bases accept only the troop strengths listed on them",
    "draw": "Special bases: after placing there, draw 1 tile",
    "erupt": "Special bases (volcanoes): after placing there, you may move a neighbouring enemy top troop to a base next to it",
    "exhume": "Special bases (graves): after placing there, you may take a tile from your discard back to your rack",
    "shield": "Special bases: troop effects do not work for a troop placed there",
    "sniper": "Special bases: after placing there, one random tile in the opponent's rack cannot be played on their next turn",
}
RULES = """Toy Battle, a two-player board game. Each player has a headquarters (H.Q.) and a rack of troop tiles.
On your turn you either draw 2 tiles (rack limit 8) or place 1 troop from your rack on a base.
A base you place on must be linked to your H.Q. through a chain of bases whose top troop is yours.
You may place on an empty base, on your own troop, or on an enemy troop of strictly lower strength; only the
top troop of a stack counts as holding the base.
You win at once by placing a troop on the enemy H.Q. (it must be linked the same way), or by reaching the
medal objective. You take a region's medals, for good, when your troops top every base around that region.
Troops by strength: """ + "; ".join(f"{TROOPS[t]} ({STRENGTH[t]}): {POWER[t]}" for t in range(8)) + "."


def _names(ter):
    return [b["name"] for b in TERRAINS[ter]["bases"]]


def describe(pool, g):
    """Text of what the player to move may know."""
    s = pool.state(g)
    T = TERRAINS[s["ter"]]
    me = s["turn"]
    side = ("Blue", "Red")
    names = _names(s["ter"])
    lines = [f"Terrain: {T['name']}. {SPECIAL[EFFECTS[T['effect']]]}. Medal objective: {T['objective']}.",
             f"You are {side[me]}. Medals: you {s['medals%d' % me]}, opponent {s['medals%d' % (1 - me)]}.",
             f"Phase: {PHASES[s['phase']]}. Turn {s['nturn']}."]
    rack = s["rack"][me]
    lines.append("Your rack: " + (", ".join(f"{TROOPS[t]}({STRENGTH[t]}) x{int(rack[t])}" for t in range(8) if rack[t]) or "empty")
                 + f". Opponent's rack: {int(s['rack'][1 - me].sum())} hidden tiles."
                 + f" Tiles left to draw: you {s['reserve%d' % me]}, opponent {s['reserve%d' % (1 - me)]}.")
    for p, who in ((me, "Your"), (1 - me, "Opponent's")):
        lines.append(f"{who} H.Q. is next to: " + "; ".join(", ".join(names[b] for b in h["adj"]) for h in T["hqs"][p]) + ".")
    lines.append("Bases (name: top troop, stack height; neighbours):")
    for b, base in enumerate(T["bases"]):
        st = s["stacks"][b]
        top = "empty" if not st else f"{'yours' if st[-1][0] == me else 'enemy'} {TROOPS[st[-1][1]]}({STRENGTH[st[-1][1]]}), height {len(st)}"
        tag = " [special]" if base["special"] else ""
        if base["gate"] != 255:
            tag += " accepts only strengths " + ",".join(STRENGTH[t] for t in range(1, 8) if base["gate"] >> t & 1) + " and the joker"
        lines.append(f"  {base['name']}{tag}: {top}; next to " + ", ".join(names[n] for n in base["adj"]))
    lines.append("Regions (medals: bases around): " + "; ".join(
        f"{r['medals']}: {' '.join(names[b] for b in r['bases'])}" for r in T["regions"]) + ".")
    return "\n".join(lines)


def option_text(a, pool, g):
    s = pool.state(g)
    T = TERRAINS[s["ter"]]
    names = _names(s["ter"])
    me = s["turn"]
    if a == A_DRAW:
        return "Draw 2 tiles instead of placing"
    if a == A_SKIP:
        return "Skip the optional effect"
    if a < A_BASE:
        t, b = divmod(a - A_PLACE, 17)
        if b >= 15:
            return f"Place {TROOPS[t]}({STRENGTH[t]}) on the enemy H.Q.: wins the game"
        st = s["stacks"][b]
        on = "empty base" if not st else f"{'your own' if st[-1][0] == me else 'enemy'} {TROOPS[st[-1][1]]}({STRENGTH[st[-1][1]]})"
        return f"Place {TROOPS[t]}({STRENGTH[t]}) on base {names[b]} ({on})"
    if a < A_TYPE:
        b = a - A_BASE
        st = s["stacks"][b]
        top = f"{TROOPS[st[-1][1]]}({STRENGTH[st[-1][1]]})" if st else "nothing"
        return {2: f"Destroy the enemy {top} on base {names[b]}",
                3: f"Take your {top} on base {names[b]} back to your rack",
                4: f"Move the enemy {top} away from base {names[b]}",
                5: f"Move it onto base {names[b]} (now holding {top})"}.get(s["phase"], f"Choose base {names[b]}")
    return f"Take {TROOPS[a - A_TYPE]}({STRENGTH[a - A_TYPE]}) from your discard back to your rack"


def draw(pool, g, size=768):
    """A drawing of the board as the player to move sees it (own drawing, no game artwork)."""
    from PIL import Image, ImageDraw, ImageFont
    s = pool.state(g)
    T = TERRAINS[s["ter"]]
    me = s["turn"]
    W, H = size, int(size * 1.66) + 90
    im = Image.new("RGB", (W, H), "#f4f1e8")
    d = ImageDraw.Draw(im)
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", size // 38)
        small = ImageFont.truetype("DejaVuSans.ttf", size // 48)
    except OSError:
        font = small = ImageFont.load_default()
    col = ("#2563c9", "#d23a2e")
    pos = {b["name"]: (b["x"] / 100 * W, b["y"] / 100 * W) for b in T["bases"]}
    for p in (0, 1):
        for h in T["hqs"][p]:
            pos[h["name"]] = (h["x"] / 100 * W, h["y"] / 100 * W)
    for a, b in T["edges"]:
        d.line([pos[a], pos[b]], fill="#8a8578", width=4)
    for r in T["regions"]:
        cx = sum(T["bases"][b]["x"] for b in r["bases"]) / len(r["bases"]) / 100 * W
        cy = sum(T["bases"][b]["y"] for b in r["bases"]) / len(r["bases"]) / 100 * W
        d.text((cx, cy), f"{r['medals']}★", fill="#a07a00", font=small, anchor="mm")
    R = W * 0.055
    for p in (0, 1):
        for h in T["hqs"][p]:
            x, y = pos[h["name"]]
            d.rectangle((x - R, y - R, x + R, y + R), fill=col[p], outline="black", width=3)
            d.text((x, y), "HQ", fill="white", font=font, anchor="mm")
    for b, base in enumerate(T["bases"]):
        x, y = pos[base["name"]]
        st = s["stacks"][b]
        fill = "#ffffff" if not st else col[st[-1][0]]
        d.ellipse((x - R, y - R, x + R, y + R), fill=fill, outline="#c08a00" if base["special"] else "black",
                  width=6 if base["special"] else 2)
        if st:
            d.text((x, y), f"{TROOPS[st[-1][1]]}\n{STRENGTH[st[-1][1]]}", fill="white", font=small, anchor="mm", align="center")
        d.text((x, y + R + size // 60), base["name"], fill="black", font=font, anchor="mt")
    y0 = int(W * 1.66)
    rack = s["rack"][me]
    d.text((10, y0 + 6), f"You are {('Blue', 'Red')[me]}. Medals: Blue {s['medals0']}, Red {s['medals1']} (objective {T['objective']}).",
           fill="black", font=font)
    d.text((10, y0 + 34), "Your rack: " + ", ".join(f"{TROOPS[t]}({STRENGTH[t]})x{int(rack[t])}" for t in range(8) if rack[t]),
           fill=col[me], font=font)
    d.text((10, y0 + 62), f"Opponent's rack: {int(s['rack'][1 - me].sum())} hidden tiles", fill=col[1 - me], font=font)
    return im


def _b64(im):
    b = io.BytesIO()
    im.save(b, "PNG")
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


class Client:
    def __init__(self, model="clef", url=None, key_file=None, retries=6):
        self.model = model
        self.url = url or os.environ["DECISION_URL"]
        self.key = open(key_file or os.environ["DECISION_KEY_FILE"]).read().strip()
        self.retries = retries
        self.calls = self.tokens = 0
        self.seconds = 0.0

    def ask(self, body):
        data = json.dumps({"model": self.model, **body}).encode()
        for k in range(self.retries):
            req = urllib.request.Request(self.url, data, {"Authorization": "Bearer " + self.key, "Content-Type": "application/json"})
            t = time.time()
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    out = json.load(r)
                self.calls += 1
                self.tokens += out.get("usage", {}).get("input_tokens", 0)
                self.seconds += time.time() - t
                return out
            except urllib.error.HTTPError as e:
                if e.code < 500 and e.code != 429:
                    raise RuntimeError(f"{e.code}: {e.read()[:500]!r}")
                err = e
            except (urllib.error.URLError, OSError, json.JSONDecodeError) as e:
                err = e
            time.sleep(1.5 * 2 ** k)
        raise RuntimeError(f"decision model unreachable: {err}")


def request(pool, g, mode="text"):
    """(request body, legal action ids).  mode: text, image or both."""
    legal = np.nonzero(pool.legal(g))[0].tolist()
    body = {"questions": {"move": {"type": "choice",
                                   "instructions": "You are the player to move and want to win. Which move is best?",
                                   "criteria": {f"m{a}": option_text(a, pool, g) for a in legal}}}}
    if mode in ("text", "both"):
        body["state"] = RULES + "\n\n" + describe(pool, g)
    else:
        body["state"] = RULES + "\n\nThe board is in the attached image. Circles are bases (name underneath, top troop inside, " \
                        "blue or red by owner, white if empty, gold ring if special), squares are the H.Q.s, lines are paths."
    if mode in ("image", "both"):
        body["images"] = [_b64(draw(pool, g))]
    return body, legal


def probabilities(client, pool, g, mode="text"):
    """Probability per legal action, as a dict."""
    body, legal = request(pool, g, mode)
    if len(legal) == 1:
        return {legal[0]: 1.0}
    pr = client.ask(body)["answers"]["move"]["probabilities"]
    return {a: float(pr.get(f"m{a}", 0.0)) for a in legal}
