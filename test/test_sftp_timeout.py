"""An SFTP server that stops answering must not block the run forever."""

from __future__ import annotations

import logging
import threading

import paramiko
import pytest

import backupFTP as bftp
import conftest


class _HangingHandle(paramiko.SFTPHandle):
    release: threading.Event

    def read(self, offset, length):
        self.release.wait(30)
        return paramiko.SFTP_EOF

    def stat(self):
        return paramiko.SFTPAttributes()


def test_hanging_server_aborts_the_mirror(sftp_server, tmp_path, monkeypatch):
    for name in ("a.txt", "b.txt"):
        (sftp_server["root"] / name).write_bytes(b"x" * 100)
    release = threading.Event()
    handle = type("_Handle", (_HangingHandle,), {"release": release})
    monkeypatch.setattr(conftest._SFTPServerInterface, "open", lambda self, path, flags, attr: handle(flags))
    monkeypatch.setattr(bftp, "SFTP_TIMEOUT", 0.5, raising=False)
    logger = logging.getLogger("test.sftp_timeout")

    sftp, ssh_client = bftp.connect_sftp(
        sftp_server["host"],
        sftp_server["port"],
        sftp_server["user"],
        sftp_server["password"],
        None,
        sftp_server["known_hosts_file"],
        logger,
    )
    errors: list[BaseException] = []
    skipped: list[str] = []

    def mirror():
        try:
            stats = {"files": 0, "bytes": 0, "hardlinked": 0}
            bftp.mirror_sftp(sftp, "/", tmp_path / "out", logger, skipped, [], stats)
        except BaseException as exc:  # handed over to the main thread
            errors.append(exc)

    # In a thread, so that the test fails instead of hanging without the timeout.
    worker = threading.Thread(target=mirror, daemon=True)
    worker.start()
    worker.join(timeout=10)
    hung = worker.is_alive()
    release.set()
    ssh_client.close()

    assert not hung, "mirror_sftp is still waiting for the server"
    assert not skipped  # a dead connection is not a single unreadable file
    with pytest.raises(bftp.DownloadError, match="stopped responding"):
        raise errors[0]
