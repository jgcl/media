#!/usr/bin/env python3
"""Pause qBittorrent downloads when the media filesystem runs low on space."""

import argparse
from contextlib import contextmanager, suppress
from http.cookiejar import CookieJar
import json
import os
from pathlib import Path
import subprocess
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, ProxyHandler, build_opener

DOWNLOAD_STATES = {
    "allocating",
    "downloading",
    "forcedDL",
    "forcedMetaDL",
    "metaDL",
    "queuedDL",
    "stalledDL",
}


@contextmanager
def qbittorrent(origin, credentials_path):
    client = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))
    client.addheaders = [("Referer", origin + "/")]

    def request(endpoint, parameters=None):
        data = None if parameters is None else urlencode(parameters).encode()
        with client.open(f"{origin}/api/v2/{endpoint}", data, timeout=4) as response:
            return response.status, response.read()

    credentials = json.loads(credentials_path.read_text())
    status, body = request("auth/login", {
        "username": credentials["username"],
        "password": credentials["password"],
    })
    if status != 204 and body != b"Ok.":
        raise RuntimeError("qBittorrent recusou o login")

    def api(endpoint, parameters=None):
        return request(endpoint, parameters)[1]

    try:
        yield api
    finally:
        with suppress(OSError):
            api("auth/logout", {})


def apply_limits(api, usage, pause_at, resume_below, state_file, dry_run=False):
    blocked = state_file.exists()
    if usage < pause_at and not blocked:
        if dry_run:
            print(f"Uso {usage}%. Nenhuma pausa necessária.")
        return

    tracked = json.loads(state_file.read_text()) if blocked else {}
    torrents = json.loads(api("torrents/info"))

    if usage >= resume_below:
        candidates = {
            torrent["hash"]: {
                "added_on": torrent["added_on"],
                "force_start": torrent["force_start"],
            }
            for torrent in torrents
            if torrent["state"] in DOWNLOAD_STATES and torrent["progress"] < 1
        }
        if dry_run:
            print(f"Uso {usage}%. Pausaria {len(candidates)} download(s).")
            return
        current_ids = {torrent["hash"]: torrent["added_on"] for torrent in torrents}
        remaining = {
            torrent_hash: entry
            for torrent_hash, entry in tracked.items()
            if current_ids.get(torrent_hash) == entry["added_on"]
        }
        updated = candidates | remaining
        if updated != tracked or not blocked:
            # Registre as pausas antes da chamada que pode ficar sem resposta.
            staged = state_file.with_suffix(".tmp")
            staged.write_text(json.dumps(updated))
            staged.replace(state_file)
        if candidates:
            api("torrents/stop", {"hashes": "|".join(candidates)})
        if candidates or not blocked:
            print(f"Uso {usage}%. Pausados {len(candidates)} download(s). Proteção ativa.")
        return

    ready = {False: [], True: []}
    for torrent in torrents:
        previous = tracked.get(torrent["hash"])
        if (previous and previous["added_on"] == torrent["added_on"]
                and torrent["state"] == "stoppedDL" and torrent["progress"] < 1):
            ready[previous["force_start"]].append(torrent["hash"])
    count = len(ready[False]) + len(ready[True])
    if dry_run:
        print(f"Uso {usage}%. Retomaria {count} download(s).")
        return
    if ready[False]:
        api("torrents/start", {"hashes": "|".join(ready[False])})
    if ready[True]:
        api("torrents/setForceStart", {"hashes": "|".join(ready[True]), "value": "true"})
    state_file.unlink()
    print(f"Uso {usage}%. Retomados {count} download(s). Proteção liberada.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    pause_at = int(os.environ["PAUSE_AT"])
    resume_below = int(os.environ["RESUME_BELOW"])
    if not 0 < resume_below < pause_at <= 100:
        parser.error("Use 0 < RESUME_BELOW < PAUSE_AT <= 100.")

    output = subprocess.check_output(
        ["df", "--output=pcent", "--", os.environ["DISK_PATH"]], text=True
    )
    usage = int(output.split()[-1].removesuffix("%"))
    state_file = Path(os.environ["STATE_DIRECTORY"]) / "paused.json"
    if usage < pause_at and not state_file.exists() and not args.dry_run:
        return
    credentials = Path(os.environ["CREDENTIALS_DIRECTORY"]) / "qbittorrent.json"
    with qbittorrent(os.environ["QBITTORRENT_URL"].rstrip("/"), credentials) as api:
        apply_limits(api, usage, pause_at, resume_below, state_file, args.dry_run)


if __name__ == "__main__":
    main()
