"""Export a checkpoint and the card data for the browser page."""
import base64
import json
import os
import sys

import numpy as np
import torch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from hub import model as M
from hub.engine import ALL_DECKS, CARDS, COMMUNITY, DECKS, NC, NSLOT, NX, NXP, NZ, PLAIN, STARTERS, X_SLOT


def export_net(ckpt):
    """Weights as base64 float16, in the order read by loadNet() in the page.  Only the rows of the input
    table that some position in the replay buffer used are kept (the rest belong to cards outside these decks)."""
    net, ck = M.load(ckpt)
    buf = os.path.join(os.path.dirname(ckpt), "replay.npz")
    rows = np.unique(np.load(buf)["idx"]) if os.path.exists(buf) and not ck.get("_legacy_inputs") else np.arange(NX)
    rows = rows[(rows > 0) & (rows < NXP)].astype(np.int64)
    parts = []
    lin = lambda l: parts.extend([l.weight.reshape(-1), l.bias])
    norm = lambda n: parts.extend([n.weight, n.bias])
    with torch.no_grad():
        parts.extend([net.table.weight[torch.from_numpy(rows)].reshape(-1), net.bias])
        for b in net.blocks:
            norm(b.n), lin(b.f1), lin(b.f2)
        norm(net.norm), lin(net.policy), lin(net.v1), lin(net.v2), lin(net.v3)
        if net.oracle:
            parts.append(net.vtable.reshape(-1))
        data = torch.cat(parts).numpy().astype("<f2")
    return {"dim": net.dim, "blocks": net.n_blocks, "iteration": ck.get("iteration", 0), "hours": round(ck.get("elapsed", 0) / 3600, 1),
            "rows": rows.tolist(), "nxp": NXP, "xslot": X_SLOT, "nslot": NSLOT if net.slots else 0, "nz": NZ if net.oracle else 0, "zd": M.ZD, "plain": list(PLAIN), "v": [net.v1.out_features, net.v2.out_features],
            "data": base64.b64encode(data.tobytes()).decode()}


def export_cards():
    used = sorted(CARDS)
    cards = {}
    for n in used:
        c = CARDS[n]
        cards[n] = {"name": c["name"], "sub": c["subtitle"], "type": c["type"], "side": c["affiliation"], "cost": c["cost"],
                    "barrier": c["barrier"], "scrap": c["presence"], "shard": c["collect_shard"], "draw": c["collect_draw"],
                    "cipher": c["cipher"], "text": c["text"], "traits": c["traits"]}
    return {"cards": cards, "decks": [{"name": s["name"], "list": [int(x) for x in d]} for s, d in zip(STARTERS + COMMUNITY, ALL_DECKS)]}
