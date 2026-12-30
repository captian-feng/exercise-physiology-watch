"""Read only prior completed runs from this same branch and workflow, never PR artifacts."""
import base64
from datetime import date
import json
import os
from pathlib import Path
import re
import subprocess
import zlib

PREFIX = "EPW_STATE_V1 "


def encode(data):
    raw = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    return PREFIX + base64.b64encode(zlib.compress(raw)).decode()


def decode(log):
    tokens = re.findall(r"EPW_STATE_V1 ([A-Za-z0-9+/=]+)", log)
    if not tokens:
        raise ValueError("no state line")
    raw = zlib.decompressobj().decompress(base64.b64decode(tokens[-1], validate=True), 2_000_000)
    data = json.loads(raw)
    date.fromisoformat(data["day"])
    for k in ("seen", "retry"):
        if not isinstance(data[k], dict):
            raise ValueError("invalid checkpoint")
        for v in data[k].values():
            date.fromisoformat(v)
    return data


def api(path):
    return subprocess.run(["gh", "api", "repos/" + os.environ["GITHUB_REPOSITORY"] + "/actions/" + path],
                          capture_output=True, text=True, check=True, timeout=25).stdout


def restore():
    target = Path(os.environ["RUNNER_TEMP"]) / "epw-previous.json"
    branch = os.environ["GITHUB_REF_NAME"]
    result = {}
    try:
        runs = json.loads(api("runs?per_page=60"))["workflow_runs"]
        prior = [r for r in runs if r["head_branch"] == branch and r["path"] == ".github/workflows/literature-recovery.yml" and
                 r["event"] in {"schedule","workflow_dispatch","workflow_run","push"} and
                 str(r["id"]) != os.environ["GITHUB_RUN_ID"] and r["status"] == "completed"]
        for r in prior[:4]:
            try:
                jobs = json.loads(api(f'runs/{int(r["id"])}/jobs'))["jobs"]
                job = next(j for j in jobs if j["name"] == "reconcile")
                result = decode(api(f'jobs/{int(job["id"])}/logs'))
                print("Previous checkpoint", r["id"])
                break
            except Exception as error:
                print("Checkpoint unavailable", int(r["id"]), type(error).__name__)
                continue
        if prior and not result:
            raise ValueError("no usable state")
    except Exception as error:
        print("::warning::No prior checkpoint accessible. Replaying the full rolling window.", type(error).__name__)
    target.write_text(json.dumps(result), encoding="utf-8")


if __name__ == "__main__":
    restore()
