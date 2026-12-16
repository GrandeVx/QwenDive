"""Install the pinned Omni subtree and verify each downloaded file on the Spark."""
import hashlib
import json
from pathlib import Path
import subprocess
from urllib.parse import quote

REPO = "https://huggingface.co/inclusionAI/Realtime-Venus"
REV = "4446d79ab89d0fbe8e1ded7ef69bce8183bfcad7"
CURL = ["curl", "-fsSL", "--retry", "5", "--connect-timeout", "20"]


def verify(path, info):
    if path.stat().st_size != info["size"]:
        return False
    if "lfs" in info:
        digest, expected = hashlib.sha256(), info["lfs"]["sha256"]
    else:
        digest = hashlib.sha1(("blob %s\0" % info["size"]).encode())
        expected = info["blobId"]
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(4 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest() == expected


def install(root, info):
    name = info["rfilename"]
    if not (name.startswith("Realtime-Venus-Omni/") or name in {"config.yaml","LICENSE","README.md","LEGAL.md"}):
        return
    path = root / name
    if not path.resolve().is_relative_to(root.resolve()) or path.is_symlink():
        raise ValueError(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name+".part")
    if part.is_symlink():
        raise ValueError(name)
    if not path.exists():
        if info["size"] == 0:
            part.touch()
        elif not part.exists() or part.stat().st_size < info["size"]:
            subprocess.run(CURL + ["-C", "-", "-o", str(part), f"{REPO}/resolve/{REV}/{quote(name)}"], check=True)
        if not verify(part, info):
            raise ValueError(f"Checksum failed. Inspect {part} before retrying.")
        part.replace(path)
    elif not verify(path, info):
        raise ValueError(f"Existing checkpoint differs. Inspect {path} before retrying.")
    print("Verified", name, flush=True)


if __name__ == "__main__":
    url = f"https://huggingface.co/api/models/inclusionAI/Realtime-Venus/revision/{REV}?blobs=true"
    manifest = json.loads(subprocess.check_output(CURL + [url]))
    if manifest["sha"] != REV:
        raise ValueError("Unexpected revision")
    for item in manifest["siblings"]:
        install(Path.home()/"qwendive-venus", item)
