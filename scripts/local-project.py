#!/usr/bin/env python3
"""Use a verified local controller registry without the GitHub admin credential."""
import argparse
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

from enroll import directory, ssh_env, ls_remote

def local_env():
    env = {k:v for k,v in os.environ.items() if not (k.startswith(("GH_", "GITHUB_", "GIT_", "ACTIONS_", "SSH_")))}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_LFS_SKIP_SMUDGE="1")
    return env

def connection(root, entry):
    name = entry["full_name"]
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",name):
        raise ValueError("Invalid registered repository")
    if entry["status"] != "verified":
        raise ValueError("Repository has not passed access verification")
    env = local_env()
    if entry["private"]:
        if entry["auth"] != "local-read-only-deploy-key":
            raise ValueError("Private repository is not enrolled")
        rid = str(entry["id"])
        if not rid.isdecimal():
            raise ValueError("Invalid repository ID")
        keydir = directory(root/"keys"/rid)
        key=keydir/"id_ed25519"
        known=root/"known_hosts"
        for path in (key,known):
            if path.is_symlink() or not path.is_file() or path.stat().st_uid!=os.getuid() or stat.S_IMODE(path.stat().st_mode)!=0o600:
                raise ValueError("Local key or host pin missing or unsafe")
        env["GIT_SSH_COMMAND"]=ssh_env(key,known)["GIT_SSH_COMMAND"]
        url=f"git@github.com:{name}.git"
    else:
        url=f"https://github.com/{name}.git"
    return url, env

def main():
    os.umask(0o077)
    if os.environ.get("GITHUB_ACTIONS")=="true":
        raise ValueError("Local controller cannot run inside Actions")
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",required=True,type=Path,help="Private local controller directory")
    sub=parser.add_subparsers(dest="command",required=True)
    sub.add_parser("list")
    check=sub.add_parser("check");check.add_argument("repo")
    clone=sub.add_parser("clone");clone.add_argument("repo");clone.add_argument("destination",type=Path)
    a=parser.parse_args()
    root=directory(a.root)
    registry=root/"repositories.json"
    if registry.is_symlink() or not registry.is_file() or stat.S_IMODE(registry.stat().st_mode)!=0o600:
        raise ValueError("Private repository registry missing or unsafe")
    data=json.loads(registry.read_text())
    if data.get("schema")!=1:
        raise ValueError("Unsupported registry")
    entries=data["repos"]
    if a.command=="list":
        for e in entries:
            print(f"{e['full_name']}\t{e['visibility']}\t{e['status']}\t{e.get('profile','custom')}")
        return 0
    matches=[e for e in entries if e["full_name"].casefold()==a.repo.casefold()]
    if len(matches)!=1:
        raise ValueError("Repository not uniquely registered")
    entry=matches[0]
    url,env=connection(root,entry)
    sha=ls_remote(url,env)
    if a.command=="check":
        print(f"{entry['full_name']}: read verified; HEAD {sha}")
        return 0
    target=a.destination.expanduser().absolute()
    if target.exists() or target.is_symlink():
        raise ValueError("Refusing to overwrite clone destination")
    if not target.parent.is_dir(): raise ValueError("Destination parent must exist")
    if sha=="empty":
        raise ValueError("Repository has no commit to build")
    branch=entry["default_branch"]
    if not branch or branch.startswith("-"):
        raise ValueError("Invalid repository branch")
    # Do not initialize submodules or run project code. Ignore global credential
    # helpers; the one repo key only lives in this git subprocess's environment.
    subprocess.run(["git","-c","credential.helper=","clone","--depth","1","--single-branch","--branch",branch,"--",url,str(target)],env=env,check=True)
    commit=subprocess.check_output(["git","-C",str(target),"rev-parse","HEAD"],env=local_env(),text=True).strip()
    print(f"Clone ready: {entry['full_name']} @ {commit}; profile {entry.get('profile','custom')}")
    return 0

if __name__=="__main__":
    try: sys.exit(main())
    except (ValueError,RuntimeError,OSError,KeyError,subprocess.SubprocessError) as exc:
        print("Local access failed: "+type(exc).__name__+": "+str(exc) if isinstance(exc,ValueError) else "Local access failed: "+type(exc).__name__,file=sys.stderr)
        sys.exit(1)
