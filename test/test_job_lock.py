"""Two runs of the same job must not work on the same directory at once: the
rotation of one run removes the tmp_* directory of the other."""

from __future__ import annotations

import fcntl
from unittest import mock

import backupFTP as bftp


def _job(ftp_server, tmp_path, job_factory):
    return job_factory(
        sourceserver=ftp_server["host"],
        ftp_port=ftp_server["port"],
        ftpuser=ftp_server["user"],
        password=ftp_server["password"],
        base_dir=tmp_path / "bak",
    )


def test_second_run_is_refused_and_leaves_the_active_run_alone(ftp_server, tmp_path, job_factory):
    (ftp_server["root"] / "a.txt").write_bytes(b"AAAA")
    job = _job(ftp_server, tmp_path, job_factory)
    job_dir = job.base_dir / job.key
    active_tmp = job_dir / "tmp_20260101_000000"
    active_tmp.mkdir(parents=True)
    (active_tmp / "partial.txt").write_bytes(b"still downloading")

    with open(job_dir / ".lock", "w") as other_run, mock.patch.object(bftp, "send_mail") as send_mail:
        fcntl.flock(other_run, fcntl.LOCK_EX)
        assert bftp.run_job(job) is False

    assert (active_tmp / "partial.txt").exists()
    assert not [d for d in job_dir.iterdir() if d.is_dir() and d != active_tmp]
    assert len(list(job_dir.glob("*.failed.log"))) == 1
    send_mail.assert_called_once()
    assert "still active" in send_mail.call_args.args[5]


def test_lock_is_released_after_a_run(ftp_server, tmp_path, job_factory):
    (ftp_server["root"] / "a.txt").write_bytes(b"AAAA")
    job = _job(ftp_server, tmp_path, job_factory)

    assert bftp.run_job(job) is True
    with open(job.base_dir / job.key / ".lock", "w") as probe:
        fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)  # raises if still held
