#!/usr/bin/env python3
"""Synchronize a sealed GitHub publication into a server-local static root.

GitHub remains the source of truth. This command only clones the requested
publication ref, verifies publication.json and every file digest, and promotes
an immutable local release by symlink swap. It never edits DNS, OpenResty, or
old releases, and it never stores the GitHub credential in the checkout.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import tempfile
import time

DEFAULT_REPO = "WolfeOvO/minecraft-site-public"
DEFAULT_TOKEN_FILE = "/home/hermes/.config/gh/hosts.yml"


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def safe_rel(value: str) -> str:
    path = PurePosixPath(value)
    if (not value or path.is_absolute() or ".." in path.parts
            or "\\" in value or str(path) != value):
        raise ValueError(f"unsafe publication path: {value!r}")
    return value


def _site_maps(document: dict) -> dict[str, dict[str, str]]:
    sites = document.get("sites") or {}
    if not isinstance(sites, dict) or set(sites) - {"mc", "game", "svdl"}:
        raise ValueError("publication has an invalid site namespace")
    normalized: dict[str, dict[str, str]] = {}
    for site, files in sites.items():
        if not isinstance(files, dict) or "index.html" not in files:
            raise ValueError(f"publication has no complete {site} file map")
        rows: dict[str, str] = {}
        for name, digest in files.items():
            safe_rel(name)
            if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
                raise ValueError(f"invalid digest for {site}/{name}")
            rows[name] = digest
        normalized[site] = rows
    if "mc" not in normalized:
        raise ValueError("publication has no complete MC file map")
    return normalized


def read_publication(root: Path) -> tuple[str, dict[str, str]]:
    path = root / "publication.json"
    document = json.loads(path.read_text())
    if document.get("schema") != 1:
        raise ValueError("unsupported publication schema")
    commit = document.get("producer_commit") or document.get("source_commit")
    if not isinstance(commit, str) or len(commit) != 40 or any(c not in "0123456789abcdef" for c in commit):
        raise ValueError("publication has no valid producer commit")
    return commit, _site_maps(document)["mc"]


def verify_tree(root: Path, files: dict[str, str], site_maps: dict[str, dict[str, str]] | None = None) -> None:
    site_maps = site_maps or {"mc": files}
    for site, expected_files in site_maps.items():
        expected = set(expected_files)
        actual = set()
        site_root = root / "sites" / site
        for path in site_root.rglob("*"):
            if path.is_symlink():
                raise ValueError(f"symlink in publication tree: {path}")
            if path.is_file():
                actual.add(path.relative_to(site_root).as_posix())
        if actual != expected:
            missing = sorted(expected - actual)[:5]
            extra = sorted(actual - expected)[:5]
            raise ValueError(f"{site} publication file set differs; missing={missing}, extra={extra}")
        for name, digest in expected_files.items():
            path = site_root / name
            if sha256(path) != digest:
                raise ValueError(f"publication digest differs: {site}/{name}")

    return


def _verify_mc_tree_legacy(root: Path, files: dict[str, str]) -> None:
    """Retained only as a narrow helper for older callers."""
    expected = set(files)
    actual = set()
    for path in (root / "sites" / "mc").rglob("*"):
        if path.is_symlink():
            raise ValueError(f"symlink in publication tree: {path}")
        if path.is_file():
            actual.add(path.relative_to(root / "sites" / "mc").as_posix())
    if actual != expected:
        missing = sorted(expected - actual)[:5]
        extra = sorted(actual - expected)[:5]
        raise ValueError(f"publication file set differs; missing={missing}, extra={extra}")
    for name, digest in files.items():
        path = root / "sites" / "mc" / name
        if sha256(path) != digest:
            raise ValueError(f"publication digest differs: {name}")


def askpass_script(path: Path, token_file: Path) -> None:
    path.write_text(
        "#!/bin/sh\n"
        "case \"$1\" in\n"
        "  *Username*) printf '%s\\n' x-access-token ;;\n"
        f"  *) grep -m1 'oauth_token:' {str(token_file)!r} | cut -d: -f2- | tr -d ' \\\"\\047' ;;\n"
        "esac\n"
    )
    path.chmod(0o700)


def clone_ref(repo: str, ref: str, destination: Path, token_file: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="mc-git-auth-", dir=str(destination.parent)) as tmp:
        askpass = Path(tmp) / "askpass"
        askpass_script(askpass, token_file)
        env = dict(os.environ)
        env.update(GIT_ASKPASS=str(askpass), GIT_TERMINAL_PROMPT="0")
        subprocess.run([
            "git", "clone", "--filter=blob:none", "--no-checkout",
            "--single-branch", "--branch", ref,
            f"https://github.com/{repo}.git", str(destination)
        ], check=True, env=env)
        subprocess.run(["git", "sparse-checkout", "set", "--no-cone", "publication.json", "sites/**"],
                       check=True, cwd=destination, env=env)
        subprocess.run(["git", "checkout", "--detach", f"origin/{ref}"],
                       check=True, cwd=destination, env=env)


def promote(checkout: Path, publication_root: Path, commit: str, files: dict[str, str]) -> Path:
    publication_root = publication_root.resolve()
    if publication_root in (Path("/"), Path("/opt"), Path("/data")):
        raise ValueError("refuse to use a broad publication root")
    releases = publication_root / "releases"
    releases.mkdir(parents=True, exist_ok=True)
    target = releases / commit
    if target.exists():
        if target.is_symlink() or not target.is_dir():
            raise ValueError("existing release path is unsafe")
        if not (target / "publication.json").is_file():
            raise ValueError("existing release metadata is missing")
        stored = json.loads((target / "publication.json").read_text())
        if stored.get("schema") != 1 or (stored.get("producer_commit") or stored.get("source_commit")) != commit:
            raise ValueError("existing release metadata differs")
        actual = {p.relative_to(target / "sites" / "mc").as_posix(): sha256(p)
                  for p in (target / "sites" / "mc").rglob("*") if p.is_file()}
        if actual != files:
            raise ValueError("existing immutable release differs")
    else:
        stage = releases / f".stage-{commit}-{os.getpid()}"
        if stage.exists():
            raise ValueError("stale stage path exists")
        shutil.copytree(checkout / "sites", stage / "sites", symlinks=False)
        actual = {p.relative_to(stage / "sites" / "mc").as_posix(): sha256(p)
                  for p in (stage / "sites" / "mc").rglob("*") if p.is_file()}
        if actual != files:
            shutil.rmtree(stage)
            raise ValueError("staged release differs")
        shutil.copy2(checkout / "publication.json", stage / "publication.json")
        os.replace(stage, target)
    link = publication_root / "current"
    temporary = publication_root / f".current-{os.getpid()}"
    if temporary.exists() or temporary.is_symlink():
        temporary.unlink()
    temporary.symlink_to(target)
    os.replace(temporary, link)
    return target


def sync(repo: str, ref: str, publication_root: Path, token_file: Path, receipt: Path) -> dict:
    started = time.time()
    with tempfile.TemporaryDirectory(prefix="mc-publication-") as temporary:
        checkout = Path(temporary) / "checkout"
        clone_ref(repo, ref, checkout, token_file)
        commit, files = read_publication(checkout)
        document = json.loads((checkout / "publication.json").read_text())
        verify_tree(checkout, files, _site_maps(document))
        target = promote(checkout, publication_root, commit, files)
    result = {
        "success": True,
        "repo": repo,
        "ref": ref,
        "commit": commit,
        "files": len(files),
        "target": str(target),
        "publication_root": str(publication_root),
        "elapsed": round(time.time() - started, 3),
    }
    receipt.parent.mkdir(parents=True, exist_ok=True)
    receipt.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=DEFAULT_REPO)
    parser.add_argument("--ref", default="pages-release")
    parser.add_argument("--publication-root", type=Path, required=True)
    parser.add_argument("--token-file", type=Path, default=Path(DEFAULT_TOKEN_FILE))
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    if not args.token_file.is_file():
        raise SystemExit("GitHub read credential file is missing")
    result = sync(args.repo, args.ref, args.publication_root, args.token_file, args.receipt)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
