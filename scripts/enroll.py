#!/usr/bin/env python3
"""Enroll independently scoped SSH read access for a trusted local CI controller.

Not intended to run in Actions or to upload private credentials anywhere.
"""
import argparse
import json
import os
import re
import shlex
import stat
import subprocess
import sys
import time
from pathlib import Path

TITLE = "Local CI controller (read-only)"
def gh(endpoint, *args, payload=None):
    # GitHub admin credential is held by local gh; never copy it into a build.
    cmd = ["gh", "api", endpoint, *args]
    inp = None
    if payload is not None:
        cmd += ["--input","-"]
        inp=json.dumps(payload)
    run = subprocess.run(cmd, input=inp, text=True, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, timeout=60)
    if run.returncode:
        raise RuntimeError("GitHub API request failed")
    return json.loads(run.stdout)
def gh_pages(endpoint):
    out = []
    page = 1
    while True:
        records = gh(endpoint + ("&" if "?" in endpoint else "?") + f"per_page=100&page={page}")
        if not isinstance(records,list):
            raise ValueError("Unexpected API result")
        out += records
        if len(records)<100:
            return out
        page += 1
def directory(path):
    path = path.expanduser().absolute()
    if path.is_symlink():
        raise ValueError("Refuse symbolic-link credential directory")
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    st=path.stat()
    if st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) != 0o700:
        raise ValueError("Credential directory must be owned locally and mode 0700")
    return path
def atomic_json(path, value):
    tmp=path.with_suffix(".tmp")
    with tmp.open("w",encoding="utf-8") as f:
        json.dump(value,f,indent=2); f.write("\n")
    os.chmod(tmp,0o600)
    os.replace(tmp,path)
def pin_hosts(root):
    keys=gh("meta")["ssh_keys"]
    if not keys or not all(k.startswith(("ssh-ed25519 ","ecdsa-sha2-nistp256 ","ssh-rsa ")) for k in keys):
        raise ValueError("Unexpected GitHub verified host keys")
    path=root/"known_hosts"
    tmp=root/"known_hosts.tmp"
    tmp.write_text("".join("github.com "+k+"\n" for k in keys))
    os.chmod(tmp,0o600)
    os.replace(tmp,path)
    return path
def ssh_env(key, known_hosts):
    env=os.environ.copy()
    env.update(GIT_TERMINAL_PROMPT="0", GIT_SSH_COMMAND=" ".join(shlex.quote(x) for x in [
       "ssh","-F","/dev/null","-i",str(key),"-o","IdentitiesOnly=yes","-o",
       "StrictHostKeyChecking=yes","-o",f"UserKnownHostsFile={known_hosts}",
       "-o","BatchMode=yes","-o","ConnectTimeout=10","-o","PasswordAuthentication=no",
       "-o","ForwardAgent=no","-o","IdentityAgent=none"]))
    return env
def ls_remote(url, env):
    check=subprocess.run(["git","ls-remote",url,"HEAD"],env=env,stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE,text=True,timeout=45)
    if check.returncode:
        raise RuntimeError("Read-only git authentication failed")
    value=check.stdout.strip()
    if not value:
        return "empty"
    sha=value.split()[0]
    if not re.fullmatch("[a-f0-9]{40}",sha):
        raise ValueError("Unexpected remote HEAD")
    return sha
def create_key(root, repo):
    repo_id=str(repo["id"])
    keydir=directory(root/"keys"/repo_id)
    key=keydir/"id_ed25519"
    pub=key.with_suffix(".pub")
    if key.exists() != pub.exists():
        raise ValueError("Incomplete local keypair; no overwrite")
    if not key.exists():
        subprocess.run(["ssh-keygen","-q","-t","ed25519","-N","","-C","local-ci-read-only","-f",str(key)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=30)
    if key.is_symlink() or pub.is_symlink() or stat.S_IMODE(key.stat().st_mode) != 0o600:
        raise ValueError("Unsafe private key file")
    public=pub.read_text().strip()
    local_parts=public.split()[:2]
    # Verify the public key actually corresponds to the local private key.
    derived=subprocess.check_output(["ssh-keygen","-y","-f",str(key)],text=True,timeout=15).split()[:2]
    if derived != local_parts:
        raise ValueError("Local private and public key differ")
    keys=gh_pages(f"repos/{repo['full_name']}/keys")
    match=next((k for k in keys if k["key"].split()[:2]==local_parts),None)
    created=False
    if match:
        if not match.get("read_only"):
            raise ValueError("Existing key is not read-only; refusing to use")
    else:
        # Never replace another person's key or existing project pairing.
        match=gh(f"repos/{repo['full_name']}/keys","-X","POST",payload={"title":TITLE,"key":public,"read_only":True})
        created=True
        if not match.get("read_only"):
            raise ValueError("GitHub did not confirm read-only")
    return key, match["id"], created
def suggested(repo, paths):
    if repo["size"] == 0:
        return "empty"
    names={p.lower() for p in paths}
    lang=repo.get("language")
    if "pubspec.yaml" in names:
        return "flutter-android"
    if "package.json" in names:
        return "node"
    if "go.mod" in names:
        return "go-dotnet"
    if "sdkconfig.defaults" in names or ("cmakelists.txt" in names and "main" in names and lang in {"C","C++"}):
        return "esp-idf"
    if lang=="Python" or names.intersection({"pyproject.toml","requirements.txt","setup.py","setup.cfg"}):
        return "python"
    if lang=="Dart": return "flutter-android (inspect subdirectory)"
    if lang in {"TypeScript","JavaScript","Vue"}: return "node (inspect subdirectory)"
    if lang=="Go": return "go-dotnet (inspect subdirectory)"
    if lang=="PHP": return "custom (PHP/Composer)"
    if lang in {"C","C++"}: return "custom (Arduino/native; inspect toolchain)"
    if lang=="C#": return "custom (.NET)"
    return "custom or documentation"
def enroll(args):
    if os.environ.get("GITHUB_ACTIONS") == "true":
        raise ValueError("This is an owner-side tool, not a hosted workflow")
    os.umask(0o077)
    owner=gh("user")["login"]
    if owner.lower()!=args.owner.lower():
        raise ValueError("Authenticated account does not match explicit owner")
    root=directory(args.root)
    directory(root/"keys")
    known_hosts=pin_hosts(root)
    repos=gh_pages("user/repos?affiliation=owner&sort=full_name")
    repos=[r for r in repos if r["owner"]["login"].lower()==owner.lower()]
    if args.command=="one":
        repos=[r for r in repos if r["full_name"].lower()==args.repo.lower()]
        if len(repos)!=1: raise ValueError("Repository not found in owned inventory")
    if not repos: raise ValueError("No owned repositories")
    registry=root/"repositories.json"
    old=json.loads(registry.read_text())["repos"] if registry.exists() else []
    entries={entry["id"]:entry for entry in old}
    for repo in repos:
        name=repo["full_name"]
        entry={k:repo.get(k) for k in ("id","full_name","default_branch","visibility","private","archived","fork","language","size")}
        try:
            # Root filenames only: no code, secrets, workflows or data values.
            paths=[]
            if repo["size"]>0:
                try:
                    tree=gh(f"repos/{name}/git/trees/{repo['default_branch']}")
                    paths=[i["path"] for i in tree.get("tree",[])]
                except (RuntimeError,KeyError):
                    pass
            entry["profile"]=suggested(repo,paths)
            if repo["private"]:
                key,kid,created=create_key(root,repo)
                entry.update(auth="local-read-only-deploy-key",key_id=kid)
                # Allow GitHub a short propagation window after adding the key.
                for attempt in range(3):
                    try:
                        sha=ls_remote(f"git@github.com:{name}.git",ssh_env(key,known_hosts))
                        break
                    except RuntimeError:
                        if attempt==2: raise
                        time.sleep(3)
                entry.update(status="verified",head=sha,created=created)
                if created: time.sleep(1.2)
            else:
                # Public repositories need no persistent credential.
                env=os.environ.copy(); env.update(GIT_TERMINAL_PROMPT="0",GIT_CONFIG_NOSYSTEM="1",GIT_CONFIG_GLOBAL="/dev/null")
                env.pop("GIT_ASKPASS",None)
                entry.update(auth="public-no-key",head=ls_remote(f"https://github.com/{name}.git",env),status="verified")
            print(f"{name}: verified ({entry['auth']})",flush=True)
        except (RuntimeError,ValueError,KeyError,subprocess.SubprocessError,OSError) as exc:
            entry.update(status="needs_review",error=type(exc).__name__+": "+str(exc) if isinstance(exc,(RuntimeError,ValueError)) else type(exc).__name__)
            print(f"{name}: needs review ({type(exc).__name__})",flush=True)
        entries[entry["id"]]=entry
        atomic_json(registry,{"schema":1,"owner":owner,"repos":sorted(entries.values(),key=lambda e:e["full_name"].lower())})
    counts={}
    for e in entries.values(): counts[e["status"]]=counts.get(e["status"],0)+1
    print(json.dumps({"total":len(entries),"status":counts},sort_keys=True),flush=True)
    return 0 if all(e["status"]=="verified" for e in entries.values()) else 1

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--owner",required=True,help="Confirm exact authenticated owner")
    p.add_argument("--root",type=Path,required=True,help="Existing or new private local credential directory (0700)")
    sub=p.add_subparsers(dest="command",required=True)
    sub.add_parser("all",help="All owned repositories; no public workflow secrets")
    q=sub.add_parser("one",help="Single owned repository");q.add_argument("repo")
    a=p.parse_args()
    try: return enroll(a)
    except (ValueError,RuntimeError,OSError,subprocess.SubprocessError) as exc:
        print("Enrollment stopped: "+type(exc).__name__,file=sys.stderr)
        return 2

if __name__=="__main__": sys.exit(main())
