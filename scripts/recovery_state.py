"""A bounded, non-secret checkpoint. Never store keys, response bodies or article text."""
from datetime import date
import json
import os
from pathlib import Path
import subprocess
import re

MAX_SIZE = 256 * 1024


def encode(data):
    return json.dumps(data,sort_keys=True,separators=(",",":"))


def decode(raw):
    if len(raw.encode()) > MAX_SIZE:
        raise ValueError("oversize checkpoint")
    data=json.loads(raw)
    date.fromisoformat(data["day"])
    for k in ("seen","retry"):
        if not isinstance(data[k],dict):
            raise ValueError("bad checkpoint")
        for name,value in data[k].items():
            if k=="seen" and not re.fullmatch("[a-f0-9]{32}",name):
                raise ValueError("unexpected fingerprint")
            date.fromisoformat(value)
    return data


def load(folder):
    path=folder/"epw-window.json"
    if not path.is_file():
        print("No saved checkpoint. Full rolling scan.")
        return {}
    try:
        prior=decode(path.read_text(encoding="utf-8"))
        print("Previous checkpoint", prior["day"], len(prior["seen"]), "signals")
        return prior
    except Exception:
        print("::warning::Invalid checkpoint. Full rolling scan.")
        return {}


def write(folder,data):
    raw=encode(data)
    if len(raw.encode())>MAX_SIZE:
        print("::warning::Checkpoint too large. Skip persistence.")
        return
    decode(raw)
    (folder/"epw-next.json").write_text(raw,encoding="utf-8")


def prepare():
    folder=Path(os.environ["RUNNER_TEMP"])
    path=folder/"epw-next.json"
    if not path.is_file():
        return
    try:
        decode(path.read_text(encoding="utf-8"))
        usage=subprocess.run(["gh","api","repos/"+os.environ["GITHUB_REPOSITORY"]+"/actions/cache/usage"],
                             capture_output=True,text=True,check=True,timeout=25)
        size=json.loads(usage.stdout)["active_caches_size_in_bytes"]
        if type(size) is not int or not 0 <= size < 8_000_000_000:
            raise ValueError("no free headroom")
    except Exception:
        print("::warning::Free cache headroom not confirmed. Skipping checkpoint.")
        return
    (folder/"epw-window.json").write_bytes(path.read_bytes())
    with open(os.environ["GITHUB_OUTPUT"],"a",encoding="utf-8") as out:
        print("save=true",file=out)


if __name__=="__main__":
    prepare()
