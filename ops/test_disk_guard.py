import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, call, patch

from disk_guard import apply_limits, main


def torrent(torrent_hash, state, progress=0.5, forced=False, added_on=1):
    return {
        "hash": torrent_hash,
        "state": state,
        "progress": progress,
        "force_start": forced,
        "added_on": added_on,
    }


class DiskGuardTest(unittest.TestCase):
    def test_pause_retry_and_resume_only_tracked_downloads(self):
        with TemporaryDirectory() as directory:
            state = Path(directory) / "paused.json"
            active = [
                torrent("active", "downloading"),
                torrent("forced", "forcedDL", forced=True),
                torrent("manual", "stoppedDL"),
                torrent("seed", "stalledUP", progress=1),
                torrent("readded", "queuedDL"),
            ]
            api = Mock(side_effect=[json.dumps(active), TimeoutError("stop")])
            with self.assertRaises(TimeoutError):
                apply_limits(api, 78, 78, 75, state)
            self.assertEqual(set(json.loads(state.read_text())), {"active", "forced", "readded"})

            api = Mock(side_effect=[json.dumps(active), b""])
            apply_limits(api, 76, 78, 75, state)
            api.assert_has_calls([
                call("torrents/info"),
                call("torrents/stop", {"hashes": "active|forced|readded"}),
            ])

            stopped = [torrent(name, "stoppedDL") for name in ("active", "forced", "manual")]
            stopped.append(torrent("readded", "stoppedDL", added_on=2))
            api = Mock(side_effect=[json.dumps(stopped), b"", b""])
            apply_limits(api, 74, 78, 75, state)
            self.assertEqual(api.call_args_list, [
                call("torrents/info"),
                call("torrents/start", {"hashes": "active"}),
                call("torrents/setForceStart", {"hashes": "forced", "value": "true"}),
            ])
            self.assertFalse(state.exists())

    def test_absolute_free_space_threshold_and_resume(self):
        with TemporaryDirectory() as directory:
            environment = {
                "PAUSE_FREE_GB": "0.15",
                "RESUME_FREE_GB": "1",
                "DISK_PATH": "/media/downloads",
                "STATE_DIRECTORY": directory,
                "CREDENTIALS_DIRECTORY": directory,
                "QBITTORRENT_URL": "http://qbittorrent:8082",
            }
            state = Path(directory) / "paused.json"
            with patch.dict("os.environ", environment, clear=True), patch("sys.argv", ["disk_guard"]), \
                    patch("disk_guard.subprocess.check_output") as df, patch("disk_guard.qbittorrent") as login:
                api = login.return_value.__enter__.return_value
                api.side_effect = [json.dumps([torrent("active", "downloading")]), b"",
                                   json.dumps([torrent("active", "stoppedDL")]), b""]
                df.return_value = "Used Available\n500000000000 150000001\n"
                main()
                self.assertFalse(state.exists())
                login.assert_not_called()
                df.return_value = "Used Available\n500000000000 150000000\n"
                main()
                self.assertTrue(state.exists())
                df.return_value = "Used Available\n500000000000 1000000001\n"
                main()
                self.assertFalse(state.exists())
                api.assert_has_calls([
                    call("torrents/info"),
                    call("torrents/stop", {"hashes": "active"}),
                    call("torrents/info"),
                    call("torrents/start", {"hashes": "active"}),
                ])

    def test_dry_run_leaves_torrents_and_state_alone(self):
        with TemporaryDirectory() as directory:
            state = Path(directory) / "paused.json"
            api = Mock(return_value=json.dumps([torrent("active", "downloading")]))
            apply_limits(api, 94, 78, 75, state, dry_run=True)
            api.assert_called_once_with("torrents/info")
            self.assertFalse(state.exists())


if __name__ == "__main__":
    unittest.main()
