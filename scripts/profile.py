#!/usr/bin/env python3
"""Run an explicitly trusted project's versioned build manifest; no shell eval."""
import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

SCHEMA = 1
PLATFORMS = {"Linux", "Windows", "macOS"}

def inside(root, name):
    p = Path(name)
    if p.is_absolute() or ".." in p.parts or not p.parts:
        raise ValueError("Expected a safe relative path")
    target = (root / p).resolve()
    if not target.is_relative_to(root):
        raise ValueError("Path escapes project/output directory")
    return target

def read_manifest(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA or not isinstance(data.get("platforms"), dict):
        raise ValueError("Unsupported manifest schema")
    if set(data["platforms"]) - PLATFORMS:
        raise ValueError("Unsupported platform")
    for os_name, spec in data["platforms"].items():
        if not isinstance(spec, dict) or not spec.get("steps"):
            raise ValueError("Missing platform build steps")
        if set(spec) - {"steps", "artifacts", "requires"}:
            raise ValueError("Unknown platform setting")
        for step in spec["steps"]:
            if (not isinstance(step.get("name"), str) or not step["name"]
                or any(c in step["name"] for c in "\r\n\t")
                or not isinstance(step.get("argv"), list) or not step["argv"]
                or not all(isinstance(a, str) and a for a in step["argv"])):
                raise ValueError("Invalid step")
        for artifact in spec.get("artifacts", []):
            if set(artifact) != {"from", "to"} or not all(isinstance(v, str) for v in artifact.values()):
                raise ValueError("Invalid artifact")
    return data

def run(root, manifest, out, os_name):
    root, out = root.resolve(), out.resolve()
    spec = read_manifest(manifest)["platforms"].get(os_name)
    if not spec:
        raise ValueError("No recipe for requested runner OS")
    out.mkdir(parents=True, exist_ok=True)
    (out / "bin").mkdir(exist_ok=True)
    failed = False
    with (out / "summary.tsv").open("w", encoding="utf-8") as report:
        for step in spec["steps"]:
            argv = [a.replace("{out}", str(out)).replace("{python}", sys.executable) for a in step["argv"]]
            cwd = inside(root, step["cwd"]) if step.get("cwd") else root
            try:
                # Windows .cmd shims are avoided by using full executable names
                # or supplying project-owned entrypoint scripts.
                rc = subprocess.run(argv, cwd=cwd, check=False, timeout=step.get("timeout", 1200)).returncode
            except (OSError, subprocess.TimeoutExpired):
                rc = 1
            report.write(f'{step["name"]}\t{"PASS" if rc == 0 else f"FAIL ({rc})"}\n')
            report.flush()
            failed |= rc != 0
        if not failed:
            for entry in spec.get("artifacts", []):
                src, dst = inside(root, entry["from"]), inside(out, entry["to"])
                if not src.exists():
                    report.write("Artifact missing\tFAIL\n")
                    failed = True
                    continue
                if src.is_dir() and any(p.is_symlink() for p in src.rglob("*")):
                    raise ValueError("Refuse artifact tree with symbolic links")
                dst.parent.mkdir(parents=True, exist_ok=True)
                if src.is_dir():
                    shutil.copytree(src, dst, dirs_exist_ok=False)
                else:
                    if dst.exists():
                        raise ValueError("Refuse overwriting artifact")
                    shutil.copy2(src, dst)
    return int(failed)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("init", help="Copy a starter manifest without overwriting")
    p.add_argument("profile", choices=["go-dotnet", "flutter-android", "node", "esp-idf", "python"])
    p.add_argument("--root", type=Path, default=Path.cwd())
    p.add_argument("--private-workflow", action="store_true", help="Also copy isolated self-hosted workflow pinned to this toolkit revision")
    p = sub.add_parser("run")
    p.add_argument("--root", type=Path, default=Path.cwd())
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--os", choices=sorted(PLATFORMS), required=True)
    args = parser.parse_args()
    if args.command == "init":
        root = args.root.resolve()
        toolkit = Path(__file__).resolve().parent.parent
        files = {
            "ci/profile.json": (toolkit / "profiles" / (args.profile + ".json")).read_bytes(),
            "ci/hosted-build.sh": (toolkit / "templates/hosted-build.sh").read_bytes(),
        }
        if args.private_workflow:
            commit = subprocess.check_output(["git", "-C", str(toolkit), "rev-parse", "HEAD"], text=True).strip()
            if subprocess.check_output(["git", "-C", str(toolkit), "status", "--porcelain"], text=True).strip():
                raise ValueError("Review and commit toolkit changes before pinning")
            files[".github/workflows/ci.yml"] = (toolkit / "templates/private-ci.yml").read_text().replace("REPLACE_WITH_REVIEWED_TOOLKIT_COMMIT", commit).encode()
        targets = {inside(root, name): payload for name, payload in files.items()}
        if any(path.exists() for path in targets):
            raise ValueError("An existing project file would be overwritten")
        for path, payload in targets.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as f:
                f.write(payload)
        print("Created starter CI files; review commands and SDK requirements before running.")
        return 0
    return run(args.root, args.manifest, args.out, args.os)

if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Profile failed: {type(exc).__name__}", file=sys.stderr)
        sys.exit(2)
