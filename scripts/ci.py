#!/usr/bin/env python3
"""Owner-side dispatch, encrypted download, authenticated decrypt and result check."""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid
import zipfile
from pathlib import Path, PurePosixPath

REPO = "esaesa/ci-workflows"
WORKFLOW = "encrypted-build.yml"
def api(endpoint, *args):
    return json.loads(subprocess.check_output(["gh","api",endpoint,*args], text=True))
def run_info(repo, rid):
    return api(f"repos/{repo}/actions/runs/{rid}")
def wait(repo, rid, deadline):
    while time.monotonic() < deadline:
        run = run_info(repo, rid)
        if run["status"] == "completed":
            return run
        time.sleep(10)
    raise TimeoutError(f"Run {rid} still pending; use fetch later.")
def dispatch(repo, deadline):
    request_id = uuid.uuid4().hex
    subprocess.run(["gh","api","--method","POST",f"repos/{repo}/actions/workflows/{WORKFLOW}/dispatches","--input","-"],input=json.dumps({"ref":"main","inputs":{"request_id":request_id}}),text=True,check=True)
    print(f"Request {request_id}",flush=True)
    while time.monotonic() < deadline:
        runs = api(f"repos/{repo}/actions/workflows/{WORKFLOW}/runs?event=workflow_dispatch&branch=main&per_page=30")["workflow_runs"]
        matched = [r for r in runs if r.get("display_title") == f"Paired CI {request_id}"]
        if len(matched) == 1:
            return matched[0]["id"]
        if len(matched) > 1:
            raise ValueError("Duplicate request IDs")
        time.sleep(5)
    raise TimeoutError("Dispatch submitted; locate request in Actions before retrying.")
def checked_zip(archive, destination):
    with zipfile.ZipFile(archive) as z:
        items = z.infolist()
        if len(items) != 1 or items[0].filename != "paired-ci-result.cms" or items[0].is_dir():
            raise ValueError("Unexpected artifact layout")
        with z.open(items[0]) as src, destination.open("xb") as dst:
            shutil.copyfileobj(src, dst)
def inspect_tar(archive, expected):
    with tarfile.open(archive, "r:gz") as tar:
        seen = {}
        for member in tar:
            path = PurePosixPath(member.name)
            if path.is_absolute() or ".." in path.parts or "\\" in member.name or not (member.isdir() or member.isfile()):
                raise ValueError("Invalid decrypted archive entry")
            name = str(path)
            if name in seen:
                raise ValueError("Duplicate archive entry")
            seen[name] = member
        def get(name):
            item = seen.get(name)
            if item is None or not item.isfile() or item.size > 4096:
                raise ValueError("Missing or invalid result metadata")
            return tar.extractfile(item).read().decode().strip()
        commit = get("source-commit.txt")
        if not re.fullmatch(r"[0-9a-f]{40}",commit) or expected and commit != expected:
            raise ValueError("Unexpected source commit")
        if "source-revision.txt" in seen and get("source-revision.txt") != commit:
            raise ValueError("Inconsistent source commit")
        ok = get("build-ok.txt")
        if ok not in {"true","false"}:
            raise ValueError("Invalid build status")
        return commit, ok == "true", sum(m.isfile() for m in seen.values())
def fetch(repo, rid, keydir, outdir, expected, keep):
    run = run_info(repo,rid)
    if run["status"] != "completed" or run["event"] != "workflow_dispatch" or run["head_branch"] != "main" or run.get("path","").split("@")[0] != f".github/workflows/{WORKFLOW}":
        raise ValueError("Run is not a completed trusted paired workflow")
    outdir.mkdir(parents=True, exist_ok=True, mode=0o700)
    artifacts = api(f"repos/{repo}/actions/runs/{rid}/artifacts?per_page=100")["artifacts"]
    recognized = [a for a in artifacts if a["name"] in {"encrypted-ci-result-Linux","encrypted-ci-result-Windows"} and not a["expired"]]
    if not recognized or len({a["name"] for a in recognized}) != len(recognized) or len(recognized) != len(artifacts):
        raise ValueError("Missing, duplicate, expired or unexpected artifacts")
    passed = run["conclusion"] == "success" and len(recognized) == 2
    commits = set()
    for item in recognized:
        os_name = item["name"].split("-")[-1]
        stem = f"result-{rid}-{os_name}"
        with tempfile.TemporaryDirectory(prefix="ci-result-",dir=outdir) as tmp:
            tmp = Path(tmp)
            zipped, cms, tgz = tmp/"artifact.zip", tmp/"encrypted.cms", tmp/"result.tgz"
            with zipped.open("wb") as output:
                subprocess.run(["gh","api",f"repos/{repo}/actions/artifacts/{item['id']}/zip"],stdout=output,check=True)
            checked_zip(zipped,cms)
            subprocess.run(["openssl","cms","-decrypt","-binary","-inform","DER","-in",str(cms),"-recip",str(keydir/"result-recipient.pem"),"-inkey",str(keydir/"result-private.pem"),"-out",str(tgz)],check=True)
            commit, ok, files = inspect_tar(tgz,expected)
            commits.add(commit)
            passed &= ok
            target = outdir/(stem+".cms")
            if target.exists():
                def digest(path):
                    h=hashlib.sha256()
                    with path.open("rb") as stream:
                        for buf in iter(lambda: stream.read(1024*1024), b""): h.update(buf)
                    return h.digest()
                if digest(target) != digest(cms):
                    raise ValueError("Existing encrypted result differs")
            else:
                with target.open("xb") as dst, cms.open("rb") as src:
                    shutil.copyfileobj(src,dst)
            if keep:
                with (outdir/(stem+".tgz")).open("xb") as dst, tgz.open("rb") as src:
                    shutil.copyfileobj(src,dst)
            print(f"{os_name}: {'PASS' if ok else 'FAIL'}; commit {commit[:8]}; {files} files; encrypted result retained",flush=True)
    if len(commits) != 1:
        raise ValueError("Runner jobs built different source commits")
    return 0 if passed else 1
def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=REPO)
    parser.add_argument("--keydir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--expect-commit")
    parser.add_argument("--keep-plaintext", action="store_true", help="Retain decrypted archive; off by default")
    parser.add_argument("--timeout", type=int, default=2400)
    sub = parser.add_subparsers(dest="command",required=True)
    sub.add_parser("build")
    p = sub.add_parser("fetch")
    p.add_argument("run_id",type=int)
    a = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",a.repo):
        parser.error("Invalid repository")
    if a.expect_commit and not re.fullmatch(r"[0-9a-f]{40}",a.expect_commit):
        parser.error("Expected full commit SHA")
    for name in ("result-recipient.pem","result-private.pem"):
        if not (a.keydir/name).is_file():
            parser.error("Recipient certificate/private key must already exist")
    deadline = time.monotonic()+a.timeout
    rid = dispatch(a.repo,deadline) if a.command=="build" else a.run_id
    print(f"Run: https://github.com/{a.repo}/actions/runs/{rid}",flush=True)
    wait(a.repo,rid,deadline)
    return fetch(a.repo,rid,a.keydir,a.out,a.expect_commit,a.keep_plaintext)
if __name__=="__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, subprocess.SubprocessError, TimeoutError) as exc:
        print(f"CI operation failed: {exc}",file=sys.stderr)
        sys.exit(1)
