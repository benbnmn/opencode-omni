"""Register an installed Omni runtime in OpenCode Desktop's stable profile."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HOME = Path.home()
DEFAULT = HOME / ".local/share/opencode-omni"
PROFILE = HOME / "Library/Application Support/rune-opencode.stable"


def check(root):
    for name in ("mlx/bin/python", "worker.py", "plugin/plugin.toml", "plugin/init.js",
                 "moshiko/model.q4.safetensors", "vosk-model-small-de-0.15/am/final.mdl"):
        if not (root/name).is_file():
            raise SystemExit(f"Missing file: {root/name}")
    subprocess.run([root/"mlx/bin/python", "-I", "-B", "-c",
                    "import importlib.util, rustymimi, vosk; assert importlib.util.find_spec('moshi_mlx')"], check=True)


def migrate(source):
    check(source)
    if DEFAULT.exists() or DEFAULT.is_symlink():
        raise SystemExit(f"Existing runtime left untouched: {DEFAULT}")
    DEFAULT.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=DEFAULT.parent) as temp:
        stage = Path(temp)/"runtime"
        stage.mkdir()
        # Copy only installed assets. Clone files on APFS when supported.
        for item in ("worker.py", "plugin", "moshiko", "moshika", "vosk-model-small-de-0.15"):
            if (source/item).exists():
                subprocess.run(["/bin/cp", "-cR", source/item, stage/item], check=True)
        py = source/"mlx/bin/python"
        subprocess.run([py, "-I", "-m", "venv", "--without-pip", stage/"mlx"], check=True)
        packages = "mlx/lib/python3.12/site-packages"
        shutil.copytree(source/packages, stage/packages, dirs_exist_ok=True, symlinks=True)
        check(stage)
        configure(stage/"plugin", DEFAULT, stage)
        stage.rename(DEFAULT)


def configure(folder, root, assets):
    config = dict(python=str(root/"mlx/bin/python"), worker=str(root/"worker.py"),
                  models=[m for m in ("moshiko", "moshika") if (assets/m/"model.q4.safetensors").is_file()])
    if all((assets/name).is_file() for name in (
        "saturn-env/bin/python", "saturn/ready", "saturn/model.safetensors",
        "saturn/config.json", "saturn/tokenizer.json",
    )):
        config["models"].insert(0, "saturn")
    (folder/"runtime.js").write_text("module.exports = " + json.dumps(config) + "\n")


def register(root):
    check(root)
    parent = PROFILE/"plugins"
    dest = parent/"opencode-omni"
    if dest.is_symlink() or (dest.exists() and not (dest/".omni-managed").is_file()):
        raise SystemExit(f"Unmanaged plugin left untouched: {dest}")
    parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=PROFILE) as temp:
        stage = Path(temp)/"plugin"
        stage.mkdir()
        for name in ("init.js", "plugin.toml"):
            shutil.copyfile(root/"plugin"/name, stage/name)
        configure(stage, root, root)
        (stage/".omni-managed").touch()
        if dest.exists():
            for name in ("runtime.js", "init.js", "plugin.toml"):
                (stage/name).replace(dest/name)
        else:
            stage.rename(dest)
    print("Omni installiert. OpenCode mit Cmd+Q beenden und normal öffnen.")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--migrate", type=Path)
    parser.add_argument("--root", type=Path, default=DEFAULT)
    args = parser.parse_args()
    if args.migrate:
        migrate(args.migrate.resolve())
    register(args.root.resolve())
