"""Small, dependency-free GitHub Releases updater for the Windows launcher."""
from __future__ import annotations

import hashlib
import json
import os
import re
import urllib.request
from pathlib import Path

# Set this to the GitHub repository as OWNER/NAME once the repository exists.
GITHUB_REPOSITORY = "zxkiuby/LASTKEEP-Updates"
API_ROOT = "https://api.github.com/repos/{repo}/releases/latest"


def configured_repository() -> str:
    repo = os.environ.get("LASTKEEP_GITHUB_REPOSITORY", GITHUB_REPOSITORY).strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("Le dépôt GitHub n’est pas encore configuré dans launcher_updates.py.")
    return repo


def _request(url: str):
    request = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "LASTKEEP-Launcher",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    return urllib.request.urlopen(request, timeout=20)


def _version(value: str) -> tuple[int, ...]:
    cleaned = value.strip().lstrip("vV")
    if not re.fullmatch(r"\d+(?:\.\d+){1,3}", cleaned):
        raise ValueError(f"Version GitHub invalide : {value}")
    return tuple(int(part) for part in cleaned.split("."))


def check_for_update(installed_version: str) -> dict:
    repo = configured_repository()
    with _request(API_ROOT.format(repo=repo)) as response:
        release = json.load(response)
    if release.get("draft") or release.get("prerelease"):
        raise ValueError("La dernière release GitHub n’est pas une version publique.")
    version = str(release.get("tag_name", "")).lstrip("vV")
    assets = {asset.get("name"): asset.get("browser_download_url")
              for asset in release.get("assets", [])}
    installer_name = f"LASTKEEP-Setup-{version}.exe"
    installer_url = assets.get(installer_name)
    checksum_url = assets.get(installer_name + ".sha256")
    if not installer_url or not checksum_url:
        raise ValueError("Cette release ne contient pas l’installateur et son fichier SHA-256.")
    return {
        "version": version,
        "available": _version(version) > _version(installed_version),
        "installer_url": installer_url,
        "checksum_url": checksum_url,
        "installer_name": installer_name,
        "release_url": release.get("html_url", ""),
    }


def download_verified_update(info: dict) -> Path:
    target_dir = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "LASTKEEP" / "updates"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / info["installer_name"]
    with _request(info["checksum_url"]) as response:
        checksum_text = response.read(4096).decode("ascii", errors="strict")
    expected = checksum_text.split()[0].lower()
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError("Le fichier SHA-256 de la mise à jour est invalide.")
    digest = hashlib.sha256()
    temp = target.with_suffix(target.suffix + ".part")
    try:
        with _request(info["installer_url"]) as response, temp.open("wb") as output:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                output.write(chunk)
                digest.update(chunk)
        if digest.hexdigest() != expected:
            raise ValueError("La vérification SHA-256 a échoué ; l’installateur a été supprimé.")
        temp.replace(target)
    finally:
        if temp.exists():
            temp.unlink()
    return target
