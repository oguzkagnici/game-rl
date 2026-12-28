"""Rebuild the historical Hubworld lineage in an isolated output directory."""

import argparse
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
# End round, historical revision, output, trainer options. The two main stages
# share their optimizer and replay. Fix uses 270 weights with the 400 replay.
STAGES = [
    (145, "ad4a4ce2880709c32951e375ea12d95e33b6be52", "main", []),
    (400, "d8276fb09a433effae4b1f8b9f91167ad5499e60", "main", []),
    (410, "9b9222088d3ac3fdfd751ce515d52a0e7f0d7dd0", "fix", []),
    (615, "d5b1edc4382ef29271ac7e06080bdca81fd833e3", "oracle", ["--oracle"]),
    (815, "0c8a2b38d22b3a45397ec80e2394d803a929810f", "full", ["--oracle"]),
    (910, "84f127e9e813d657294a9124c82c1009b7230240", "td", ["--oracle", "--td-mix", "0.5"]),
    (
        1000,
        "f26b2780a00c220d56c9a7c62c067ab7e98720b7",
        "slots",
        ["--oracle", "--slots", "--td-mix", "0.5"],
    ),
    (1167, "6146741e50d31239b586a85b522b35a30feb9d60", "ppo", []),
]


def prepare(folder, revision, name, end, seed, threads):
    # Only extract tracked training code/data. Never switch the user's checkout.
    archive = subprocess.check_output(
        [
            "git",
            "archive",
            revision + ":hubworld",
            "hub",
            "data",
            "ppo.py" if name == "ppo" else "train.py",
        ],
        cwd=HERE.parent,
    )
    subprocess.run(["tar", "-xf", "-", "-C", folder], input=archive, check=True)
    script = folder / ("ppo.py" if name == "ppo" else "train.py")
    code = script.read_text()

    def replace(old, new):
        nonlocal code
        if code.count(old) != 1:
            raise ValueError(f"Unexpected historical source at {revision}: {old}")
        code = code.replace(old, new)

    replace(
        "torch.set_num_threads(4)", f"torch.set_num_threads({threads})\n    torch.manual_seed({seed})"
    )
    replace("np.random.default_rng(int(time.time()))", f"np.random.default_rng({seed})")
    replace("seed=int(time.time()) % 100000", f"seed={seed} % 100000")
    replace("while time.time() < deadline:", f"while it < {end}:")
    # Write the rolling checkpoint atomically. Keep milestone weights and all
    # PPO opponents. Search snapshots do not affect training.
    replace("M.save(net, ck_path,", 'M.save(net, ck_path + ".tmp",')
    if name != "ppo":
        replace(
            "        if it % 5 == 0:",
            """        os.replace(ck_path + ".tmp", ck_path)
        if it in (1, 145, 270, 400, 410, 515, 615, 705, 815, 910, 1000):""",
        )
        replace("if it % 2 == 0:", "if it == 1 or it % 2 == 0:")
        replace(
            "    replay.save(buf_path)\n",
            """    replay.save(buf_path + ".tmp.npz")
    os.replace(buf_path + ".tmp.npz", buf_path)
""",
        )
    else:
        replace(
            "        if it % cfg.save_every == 0:",
            """        os.replace(ck_path + ".tmp", ck_path)
        if it % cfg.save_every == 0:""",
        )
    script.write_text(code)
    return script


def run(root, seed, threads):
    previous = None
    for i, (end, revision, name, options) in enumerate(STAGES):
        dest = root / name
        marker = root / f"done-{name}-{end}"
        if not marker.exists():
            dest.mkdir(exist_ok=True)
            if name == "fix" and not (dest / "latest.pt").exists():
                shutil.copyfile(previous / "iter0270.pt", dest / "start.tmp")
                if not (dest / "replay.npz").exists():
                    os.link(previous / "replay.npz", dest / "replay.npz")
                os.replace(dest / "start.tmp", dest / "latest.pt")
            if i >= 3:
                # Older stages now need weights only. Bound disk use by retaining
                # replay for the active stage only.
                for _, _, old_name, _ in STAGES[:i]:
                    (root / old_name / "replay.npz").unlink(missing_ok=True)
                options = [*options, "--init", str(previous / f"iter{STAGES[i-1][0]:04d}.pt")]
            with tempfile.TemporaryDirectory(dir=root) as tmp:
                script = prepare(Path(tmp), revision, name, end, seed + i, threads)
                print(f"Starting {name} through {end}, revision {revision}, seed {seed+i}", flush=True)
                subprocess.run(
                    [sys.executable, "-u", script, "--run", dest, *options],
                    cwd=tmp,
                    env={**os.environ, "OMP_NUM_THREADS": str(threads)},
                    check=True,
                )
            marker.touch()
        previous = dest


def backup(root, target):
    """Save resume data without copying the build directories or lock file."""
    if not (root / "recipe.json").exists():
        raise ValueError("Expected an existing rebuild directory")

    # Training replaces these files atomically. Check for changes across the
    # copy, including a transition to the next stage.
    def files():
        paths = [root / "recipe.json", *root.glob("done-*")]
        for name in {s[2] for s in STAGES}:
            for pattern in ("*.pt", "log.jsonl", "replay.npz"):
                paths.extend((root / name).glob(pattern))
        return {p: (p.stat().st_ino, p.stat().st_mtime_ns) for p in paths}

    before = files()
    if not any(p.name == "latest.pt" for p in before):
        raise ValueError("Wait until the first checkpoint has been written")
    if target.exists():
        raise FileExistsError(target)
    with tempfile.NamedTemporaryFile(dir=target.parent) as tmp:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as out:
            for path in before:
                out.write(path, path.relative_to(root))
        if before != files():
            raise RuntimeError("Checkpoint changed while copying. Retry the backup.")
        with zipfile.ZipFile(tmp) as check:
            if check.testzip() is not None:
                raise RuntimeError("Archive verification failed")
        os.link(tmp.name, target)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("output", type=Path)
    ap.add_argument("--seed", type=int, default=116700)
    ap.add_argument("--threads", type=int, default=2)
    ap.add_argument("--backup", type=Path, help="archive an existing run instead of training")
    args = ap.parse_args()
    root = args.output.resolve()
    if args.backup:
        backup(root, args.backup.resolve())
        sys.exit(0)
    if args.threads < 1 or args.seed < 0:
        ap.error("use positive threads and a nonnegative seed")
    root.mkdir(parents=True, exist_ok=True)
    with (root / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        config = root / "recipe.json"
        if not config.exists() and any(p.name not in ("lock", "progress.log") for p in root.iterdir()):
            ap.error("use a new directory or a previous rebuild directory")
        spec = json.dumps(dict(seed=args.seed, threads=args.threads, stages=STAGES), indent=2)
        if config.exists() and config.read_text() != spec:
            ap.error("directory belongs to another recipe")
        if not config.exists():
            config.write_text(spec)
        run(root, args.seed, args.threads)
