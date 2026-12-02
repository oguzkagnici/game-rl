"""Export a checkpoint for the browser (weights as base64 float16).

    python web/export.py runs/main/latest.pt out.json
"""
import base64
import json
import os
import sys

import torch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from duel import model as M
from duel.cards import CARDS, ROYALS


def export_net(ckpt):
    net, ck = M.load(ckpt)
    parts = []
    lin = lambda l: parts.extend([l.weight.reshape(-1), l.bias])
    norm = lambda n: parts.extend([n.weight, n.bias])
    with torch.no_grad():                    # the order read by loadNet() in duel.js
        lin(net.inp)
        for b in net.blocks:
            norm(b.n), lin(b.f1), lin(b.f2)
        norm(net.norm), lin(net.policy), lin(net.v1), lin(net.v2)
        data = torch.cat(parts).numpy().astype("<f2")
    return net, {"dim": net.dim, "blocks": net.n_blocks, "iteration": ck.get("iteration", 0),
                 "hours": round(ck.get("elapsed", 0) / 3600, 1), "data": base64.b64encode(data.tobytes()).decode()}


def export_cards():
    return {"cards": [list(c) for c in CARDS], "royals": [list(r) for r in ROYALS]}


if __name__ == "__main__":
    _, spec = export_net(sys.argv[1])
    json.dump({"net": spec, **export_cards()}, open(sys.argv[2], "w"))
    print(f"exported round {spec['iteration']}: {len(spec['data']) // 1024} KB of weights")
