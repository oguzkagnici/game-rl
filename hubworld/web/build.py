"""Build the playable page from a checkpoint.

    python web/build.py [runs/main/latest.pt] [--no-art]

Compiles the engine to WebAssembly (clang++ with the wasm32 target, no libc needed) and writes
web/dist/index.html (page fragment for publishing) and web/dist/hubworld-standalone.html (open it from disk).
"""
import base64
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from web.export import export_cards, export_net


def about(run, spec, base=None):
    path = f"{run}/log.jsonl"
    recs = [json.loads(l) for l in open(path)] if os.path.exists(path) else []
    recs = [r for r in recs if r["iter"] <= spec["iteration"]]
    if not recs:
        return f"Round {spec['iteration']} of self-play training."
    games = sum(r['games'] for r in recs)
    first = recs[0]["iter"]
    if first > 1 and base and os.path.exists(f"{base}/log.jsonl"):      # a run that continued another run's rounds
        games += sum(r["games"] for r in map(json.loads, open(f"{base}/log.jsonl")) if r["iter"] < first)
    return (f"A network taught only by playing itself, for {recs[-1]['hours']:.1f} hours on 4 CPU cores: {spec['iteration']} rounds, "
            f"about {round(games, -2):,} games, with the whole set (starter, tournament and community decks). It has not been measured against people.")


def main(ckpt):
    os.makedirs(f"{HERE}/dist", exist_ok=True)
    wasm = f"{HERE}/dist/hub.wasm"
    subprocess.check_call(["clang++", "--target=wasm32", "-O2", "-nostdlib", "-fno-exceptions", "-fno-rtti", "-w",
                           "-Wl,--no-entry", "-Wl,--export-dynamic", "-o", wasm, f"{HERE}/wasm.cpp"])
    spec = export_net(ckpt)
    data = {**export_cards(), "about": about(os.path.dirname(ckpt), spec, next((a[7:] for a in sys.argv if a.startswith("--base=")), None)), "net": spec,
            "wasm": base64.b64encode(open(wasm, "rb").read()).decode()}
    art = f"{HERE}/art"                                         # card images, if fetched (web/fetch_art.py); text only otherwise
    if os.path.isdir(art) and "--no-art" not in sys.argv:
        data["art"] = {f[:-5]: base64.b64encode(open(f"{art}/{f}", "rb").read()).decode() for f in sorted(os.listdir(art)) if f.endswith(".webp")}
    page = open(f"{HERE}/template.html").read().replace("/*__DATA__*/", f"window.HW_DATA = {json.dumps(data)};")
    open(f"{HERE}/dist/index.html", "w").write(page)
    open(f"{HERE}/dist/hubworld-standalone.html", "w").write(
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
        '</head><body style="margin:0">' + page + "</body></html>")
    print(f"built web/dist from round {spec['iteration']} ({len(page) // 1024} KB):", data["about"])


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    main(args[0] if args else f"{ROOT}/runs/main/latest.pt")
