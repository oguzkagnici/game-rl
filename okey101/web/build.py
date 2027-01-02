"""Build the page to play 101 Okey against the bot.

    python web/build.py [runs/expert/iter00810.pt]        (needs: pip install ziglang)

Writes web/dist/index.html with bot.js beside it (to publish) and web/dist/okey101-standalone.html (one file, opens from disk);
index-tr.html and okey101-tr.html are the same in Turkish (tr.py).
"""
import base64
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import torch

import engine as E
import model as M
from tr import turkish


def main(ckpt):
    os.makedirs(f"{HERE}/dist", exist_ok=True)
    wasm = f"{HERE}/dist/okey.wasm"
    subprocess.check_call([sys.executable, "-m", "ziglang", "c++", "-target", "wasm32-wasi", "-mexec-model=reactor", "-O3", "-msimd128", "-fno-exceptions",
                           "-fno-rtti", "-w", "-rdynamic", "-s", "-o", wasm, f"{HERE}/wasm.cpp"])
    net, ck = M.load(ckpt)
    parts = []
    add = lambda l: parts.extend([l.weight.reshape(-1), l.bias])
    add(net.pi.c), add(net.pi.g)
    for b in net.pi.blocks:
        add(b.n), add(b.f1), add(b.f2)
    add(net.pi.n), add(net.tile), add(net.rest)
    w = torch.cat(parts).detach().numpy().astype("<f2")
    data = {"P": E.P, "G": E.G, "dim": net.cfg["dim"], "blocks": net.cfg["blocks"], "round": ck.get("iteration", 0),
            "wasm": base64.b64encode(open(wasm, "rb").read()).decode(), "net": base64.b64encode(w.tobytes()).decode()}
    js = f"window.OKEY = {json.dumps(data)};\n"
    page = open(f"{HERE}/template.html").read()
    open(f"{HERE}/dist/bot.js", "w").write(js)
    for end, text in (("", page), ("-tr", turkish(page))):
        open(f"{HERE}/dist/index{end}.html", "w").write(text)
        open(f"{HERE}/dist/okey101{end or '-standalone'}.html", "w").write(text.replace('<script src="bot.js"></script>', f"<script>{js}</script>"))
    print(f"built from {ckpt}: page {len(page) // 1024} KB, bot {len(js) // 1024} KB")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else f"{ROOT}/runs/expert/iter00810.pt")
