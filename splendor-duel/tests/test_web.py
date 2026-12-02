"""The JavaScript port (web/duel.js) against the C++ engine and the PyTorch network.

    python tests/test_web.py [checkpoint]

Plays games in the C++ engine, records every position (state, legal actions, features, network output,
action taken, next state) and replays them in node.  Needs node.  Without a checkpoint an untrained
network is used, which checks the arithmetic just as well.
"""
import json
import os
import subprocess
import sys
import tempfile

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from duel.engine import Pool
from duel import model as M
from web.export import export_cards, export_net

ckpt = sys.argv[1] if len(sys.argv) > 1 else f"{ROOT}/runs/main/latest.pt"
if not os.path.exists(ckpt):
    ckpt = os.path.join(tempfile.mkdtemp(), "untrained.pt")
    M.save(M.DuelNet(), ckpt, iteration=0, elapsed=0)
net, spec = export_net(ckpt)
evaluator = M.NetEvaluator(net)
rng = np.random.default_rng(0)
pool = Pool(1, seed=7)
cases = []
for g in range(60):
    pool.reset(0, g % 2)
    while True:
        legal = np.nonzero(pool.legal(0))[0]
        feat = pool.features(0)
        case = {"dump": pool.raw(0).tolist(), "legal": legal.tolist(), "feat": feat.tolist()}
        if len(cases) % 4 == 0:
            logits, v = evaluator(feat[None])
            case["logits"], case["value"] = logits[0].tolist(), float(v[0])
        a = pool.greedy(0) if rng.random() < 0.6 else int(rng.choice(legal))
        case["action"] = int(a)
        w = pool.step(0, a)
        case["next"] = pool.raw(0).tolist()
        cases.append(case)
        if w >= 0:
            break
path = os.path.join(tempfile.mkdtemp(), "cases.json")
json.dump({"net": spec, **export_cards(), "cases": cases}, open(path, "w"))
print(len(cases), "positions")
sys.exit(subprocess.call(["node", f"{ROOT}/tests/web_check.js", path]))
