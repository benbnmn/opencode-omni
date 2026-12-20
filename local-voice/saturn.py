"""Install Hardani's German Saturn model for a pre-existing Omni installation."""
import argparse
import getpass
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import venv

SOURCE = Path(__file__).resolve().parent
REPO = "keyvan-ai/Saturn-Duplex-5B-DE"
REV = "8f136e818146e10b283548e74a8c858482989ed5"
FILES = {
    "config.json": "cb2815b7faddf150c93045ad3e76d6da8e22885c",
    "tokenizer.json": "06b9509352d2af50381ab2247e083b80d32d5c0aba91c272ca9ff729b6a0e523",
    "tokenizer_config.json": "edca4d87e923f0500ec8d21999aec0ae3221f201",
    "LICENSE": "ab9f3f1f723136e063e7e05efb0f474b942740fd",
    "model.safetensors": "a62ee025d8a5c1b3d65ec39f1f0d4c715a6f27a86002e122e0e609ad6ae0bca3",
}


def valid(path, expected):
    if not path.is_file():
        return False
    if len(expected) == 64:
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest() == expected
    # Small files use the git blob id from the pinned HF revision.
    size = path.stat().st_size
    digest = hashlib.sha1(f"blob {size}".encode()+bytes(1))
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest() == expected


def weights(directory, local):
    from huggingface_hub import get_token, hf_hub_download
    from huggingface_hub.errors import HfHubHTTPError
    token = None
    for name, digest in FILES.items():
        dest = directory/name
        if valid(dest, digest):
            continue
        if name == "model.safetensors" and shutil.disk_usage(directory).free < 11_000_000_000:
            raise SystemExit("Mindestens 11 GB freien Speicher für Saturn bereitstellen.")
        if local:
            if not valid(local/name, digest):
                raise SystemExit("Fehlende oder abweichende Datei: " + name)
            shutil.copyfile(local/name, dest)
        else:
            if not token:
                token = get_token() or getpass.getpass("Hugging Face Read-Token (nur lokal, unsichtbar): ").strip()
                if not token:
                    raise SystemExit("Kein Token. Installation abgebrochen.")
            try:
                hf_hub_download(REPO, name, revision=REV, token=token, local_dir=directory)
            except HfHubHTTPError as exc:
                raise SystemExit(f"Zugriff fehlgeschlagen ({exc.response.status_code}). Bitte Freigabe und Leserechte prüfen.") from None
        if not valid(dest, digest):
            raise SystemExit("Prüfsumme stimmt nicht: " + name)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path.home()/".local/share/opencode-omni")
    parser.add_argument("--from-dir", type=Path)
    args = parser.parse_args()
    root = args.root.expanduser().resolve()
    env = root/"saturn-env"
    py = env/"bin/python"
    if not (root/"mlx/bin/python").is_file() or not (root/"moshiko/model.q4.safetensors").is_file():
        raise SystemExit("Bitte zuerst Omni installieren.")
    if Path(sys.prefix) != env:
        print("Saturn-Duplex-5B-DE von Hardani · CC BY-NC-ND 4.0 · nur nichtkommerziell")
        print("https://huggingface.co/" + REPO)
        print("Download ca. 10,6 GB. Bitte zuerst die Modellseite im Browser freischalten.")
        if input("Saturn installieren? [j/N] ").strip().lower() not in ("ja", "j", "y"):
            return
        if not py.exists():
            venv.create(env, with_pip=True)
        subprocess.run([py, "-I", "-m", "pip", "install", "--disable-pip-version-check",
                        "haru-speech-mlx==0.2.0", "sounddevice>=0.5,<1"], check=True)
        os.execv(py, [str(py), "-I", str(SOURCE/"saturn.py"), *sys.argv[1:]])
    folder = root/"saturn"
    folder.mkdir(exist_ok=True)
    weights(folder, args.from_dir)
    print("Prüfe das Modell mit Stille. Das Mikrofon bleibt aus.", flush=True)
    subprocess.run([py, "-I", "-u", SOURCE/"worker.py", "saturn-check", root], check=True,
                   env={k:v for k,v in os.environ.items() if not k.startswith(("HF_", "HUGGING"))})
    # Only update the desktop entry after actual inference succeeds.
    (folder/"ready").write_text(REV)
    for src, dest in [(SOURCE/"worker.py",root/"worker.py"),
                      (SOURCE/"gui/init.js",root/"plugin/init.js"),
                      (SOURCE/"gui/plugin.toml",root/"plugin/plugin.toml")]:
        tmp = dest.with_suffix(".omni-new")
        shutil.copyfile(src,tmp)
        tmp.replace(dest)
    subprocess.run([py, "-I", SOURCE/"register.py", "--root", root], check=True)
    print("Saturn DE ist vorausgewählt. Mit /omni-de startest du ein Gespräch.")


if __name__ == "__main__":
    os.umask(0o077)
    main()
