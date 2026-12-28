"""Exercise each historical training stage for one small update, not a strength test."""

import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import rebuild

prepare = rebuild.prepare


def small_stage(folder, revision, name, end, seed, threads):
    path = prepare(folder, revision, name, end, seed, threads)
    text = path.read_text()
    # Jump iteration counters only inside this temporary smoke-test copy.
    text = text.replace(f"while it < {end}:", f"it = {end-1}\n    while it < {end}:")
    flags = "--games 8 --iter-positions 160 --batch 32"
    if name != "ppo":
        flags += " --dim 48 --blocks 1 --capacity 2000 --fast-sims 2 --full-sims 4"
        flags += " --p-full 0.5 --p-full-window 0.2 --eval-every 9999"
    text = text.replace(
        "cfg = ap.parse_args()", f"cfg = ap.parse_args(__import__('sys').argv[1:] + '{flags}'.split())"
    )
    if end == 400:
        # Make a stand-in for the rollback weights, without optimizer state.
        text = text.replace(
            '    print("done"',
            '''    M.save(net, f"{cfg.run}/iter0270.pt", iteration=270, elapsed=elapsed)
    print("done"''',
        )
    path.write_text(text)
    return path


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, patch.object(rebuild, "prepare", small_stage):
        root = Path(tmp)
        rebuild.run(root, 1234, 1)
        for end, _, stage, _ in rebuild.STAGES:
            records = list(map(json.loads, (root / stage / "log.jsonl").read_text().splitlines()))
            assert any(r["iter"] == end for r in records)
        main = list(map(json.loads, (root / "main/log.jsonl").read_text().splitlines()))
        fix = json.loads((root / "fix/log.jsonl").read_text())
        assert fix["positions"] > main[-1]["positions"] > main[0]["positions"]
        assert (root / "ppo/latest.pt").is_file()
        print("All historical stages passed")
