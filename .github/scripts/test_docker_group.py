"""The devcontainer's `docker-group.sh` lets vscode join the group of the host's Docker socket,
whatever its GID, then runs the container's command:
`python3 -m unittest discover -s .github/scripts`.

The group is the one with the socket's GID in the container (root for 0, any other group that
has it), or else `docker`, which takes the GID. Run on a copy whose socket is one in a temporary
folder, with stand-ins for `stat`, `id`, `getent`, `groupmod`, `usermod` and `sudo` that work on
a group file of their own.
"""

import os
import shutil
import socket
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / ".devcontainer" / "docker-group.sh"
# A part of the container's groups: vscode's own is 1000, docker the feature's.
GROUPS = "root:x:0:\nusers:x:100:\ndocker:x:999:vscode\nvscode:x:1000:\n"
STAND_INS = {
    # stat -c %g SOCKET
    "stat": 'echo "$SOCKET_GID"',
    # id -G USER: the user's own group and the groups that list the user.
    "id": r"""awk -F: -v user="$2" '$3 == 1000 || ("," $4 ",") ~ ("," user ",") { print $3 }' \
  "$GROUP_FILE" | paste -sd ' '""",
    # getent group GID
    "getent": r"""awk -F: -v gid="$2" '$3 == gid { print; found = 1 } END { exit found ? 0 : 2 }' \
  "$GROUP_FILE" """,
    # groupmod --gid GID NAME
    "groupmod": r"""sed -i "s/^$3:x:[0-9]*:/$3:x:$2:/" "$GROUP_FILE" """,
    # usermod --append --groups NAME USER
    "usermod": r"""awk -F: -v OFS=: -v name="$3" -v user="$4" '
  $1 == name && ("," $4 ",") !~ ("," user ",") { $4 = $4 == "" ? user : $4 "," user }
  { print }' "$GROUP_FILE" > "$GROUP_FILE.new"
mv "$GROUP_FILE.new" "$GROUP_FILE" """,
    "sudo": 'echo "$*" >> "$LOG"\n[ -z "${SUDO_FAILS-}" ] || exit 1\nexec "$@"',
}


class DockerGroupTest(unittest.TestCase):
    def setUp(self) -> None:
        root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, root)
        self.socket = root / "docker-host.sock"
        text = SCRIPT.read_text(encoding="utf-8")
        line = next(line for line in text.splitlines() if line.startswith("socket="))
        self.script = root / "docker-group.sh"
        self.script.write_text(text.replace(line, f"socket={self.socket}", 1), encoding="utf-8")
        bin = root / "bin"
        bin.mkdir()
        for name, body in STAND_INS.items():
            (bin / name).write_text(f"#!/usr/bin/env bash\n{body}\n", encoding="utf-8")
            (bin / name).chmod(0o755)
        self.groups = root / "group"
        self.groups.write_text(GROUPS, encoding="utf-8")
        self.log = root / "sudo.log"
        self.environment = {
            **os.environ,
            "PATH": f"{bin}:{os.environ['PATH']}",
            "GROUP_FILE": str(self.groups),
            "LOG": str(self.log),
        }

    def start(self, gid: int | None, **environment: str) -> subprocess.CompletedProcess[str]:
        """One start of the container, with the host's socket in the group `gid` (None: without
        the socket): the script, then its command."""
        if gid is not None and not self.socket.exists():
            with socket.socket(socket.AF_UNIX) as listening:
                listening.bind(str(self.socket))
        return subprocess.run(
            ["bash", str(self.script), "echo", "the command runs"],
            env={**self.environment, "SOCKET_GID": str(gid), **environment},
            capture_output=True,
            text=True,
            check=True,
        )

    def calls(self) -> list[str]:
        return self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []

    def group(self, name: str) -> str:
        lines = self.groups.read_text(encoding="utf-8").splitlines()
        return next(line for line in lines if line.startswith(f"{name}:"))

    def test_vscode_joins_root_for_gid_0(self) -> None:
        self.assertEqual(self.start(0).stdout, "the command runs\n")
        self.assertEqual(self.calls(), ["usermod --append --groups root vscode"])
        self.assertEqual(self.group("root"), "root:x:0:vscode")

    def test_vscode_joins_another_group_that_has_the_gid(self) -> None:
        self.assertEqual(self.start(100).stdout, "the command runs\n")
        self.assertEqual(self.calls(), ["usermod --append --groups users vscode"])
        self.assertEqual(self.group("users"), "users:x:100:vscode")
        # At the next start vscode has the group.
        self.start(100)
        self.assertEqual(len(self.calls()), 1)

    def test_docker_takes_a_gid_no_group_has(self) -> None:
        self.assertEqual(self.start(2345).stdout, "the command runs\n")
        self.assertEqual(
            self.calls(),
            ["groupmod --gid 2345 docker", "usermod --append --groups docker vscode"],
        )
        self.assertEqual(self.group("docker"), "docker:x:2345:vscode")

    def test_a_group_vscode_has_is_kept(self) -> None:
        for gid in (999, 1000):
            with self.subTest(gid=gid):
                self.assertEqual(self.start(gid).stdout, "the command runs\n")
                self.assertEqual(self.calls(), [])
                self.assertEqual(self.groups.read_text(encoding="utf-8"), GROUPS)

    def test_without_the_socket_only_the_command_runs(self) -> None:
        started = self.start(None)
        self.assertEqual((started.stdout, started.stderr), ("the command runs\n", ""))
        self.assertEqual(self.calls(), [])

    def test_the_command_runs_when_vscode_cannot_join(self) -> None:
        started = self.start(0, SUDO_FAILS="1")
        self.assertEqual(started.stdout, "the command runs\n")
        self.assertIn("vscode could not join the group of", started.stderr)
        self.assertEqual(self.groups.read_text(encoding="utf-8"), GROUPS)


if __name__ == "__main__":
    unittest.main()
