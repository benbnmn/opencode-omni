"""Install only the Rune extension. No modification of the global OpenCode config."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import zipfile

SOURCE = Path(__file__).resolve().parent
MODELS = {
    "moshiko": ("18e4df760a34d5977a34517d7d1580e07acbb2f1", "7959d590e23c1ebc78cfa3501344a6ff331561aa0cadc4429b733b890bbc919c"),
    "moshika": ("ce562a51ae571c1a7b70e8230b9af53ecc0bee5b", "f98f2b4055823b2836d24a8db519492e4cf0a9a9f605d7fd1a41f46360457dcf"),
}
CODEC = "tokenizer-e351c8d8-checkpoint125.safetensors"
MIMI = "09b782f0629851a271227fb9d36db65c041790365f11bbe5d3d59369cf863f50"
DE = "vosk-model-small-de-0.15"


def valid(path, digest):
    if not path.is_file():
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == digest


def fetch(url, dest, digest):
    if valid(dest, digest):
        return
    temp = dest.with_suffix(".part")
    subprocess.run(["curl", "-fL", "--retry", "3", "-o", temp, url], check=True)
    if not valid(temp, digest):
        raise SystemExit("SHA-256 mismatch: " + dest.name)
    temp.replace(dest)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path.home()/".local/share/opencode-omni")
    parser.add_argument("--both", action="store_true", help="Also download the Moshika model")
    parser.add_argument("--manual", action="store_true", help="Skip automatic desktop registration")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12) or platform.system() != "Darwin" or platform.machine() != "arm64":
        raise SystemExit("Use Python 3.12 on an Apple Silicon Mac.")
    os.umask(0o077)
    root = args.root.expanduser().resolve()
    root.mkdir(exist_ok=True, parents=True)
    py = root / "mlx/bin/python"
    if not py.exists():
        subprocess.run([sys.executable, "-I", "-m", "venv", root/"mlx"], check=True)
    subprocess.run([py, "-I", "-m", "pip", "install", "--disable-pip-version-check",
                    "moshi-mlx==0.3.0", "vosk==0.3.44"], check=True)
    archive = root / "de.zip"
    fetch("https://alphacephei.com/vosk/models/" + DE + ".zip", archive,
          "b7e53c90b1f0a38456f4cd62b366ecd58803cd97cd42b06438e2c131713d5e43")
    with zipfile.ZipFile(archive) as z:
        z.extractall(root)
    available = []
    for name, (rev, digest) in MODELS.items():
        folder = root/name
        if name == "moshika" and not args.both and not folder.exists():
            continue
        folder.mkdir(exist_ok=True)
        base = f"https://huggingface.co/kyutai/{name}-mlx-q4/resolve/{rev}/"
        fetch(base+"model.q4.safetensors", folder/"model.q4.safetensors", digest)
        if name == "moshika" and not (folder/CODEC).exists():
            os.link(root/"moshiko"/CODEC, folder/CODEC)
        fetch(base+CODEC, folder/CODEC, MIMI)
        available.append(name)
    gui = root/"plugin"
    gui.mkdir(exist_ok=True)
    shutil.copyfile(SOURCE/"worker.py", root/"worker.py")
    for filename in ("init.js", "plugin.toml"):
        shutil.copyfile(SOURCE/"gui"/filename, gui/filename)
    config = dict(python=str(py), worker=str(root/"worker.py"), models=available)
    (gui/"runtime.js").write_text("module.exports = " + json.dumps(config) + "\n")
    if not args.manual:
        subprocess.run([sys.executable, "-I", SOURCE/"register.py", "--root", root], check=True)
    print("Plugin ready:", gui)


if __name__ == "__main__":
    main()
