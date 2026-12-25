"""A wiped server must not push the good generations out of the rotation."""

from __future__ import annotations

from unittest import mock

import pytest

import backupFTP as bftp


@pytest.fixture
def run(ftp_server, tmp_path, job_factory):
    """Runs the job once per call, each time with its own timestamp."""
    counter = iter(range(1, 60))

    def _run(**overrides):
        job = job_factory(
            sourceserver=ftp_server["host"],
            ftp_port=ftp_server["port"],
            ftpuser=ftp_server["user"],
            password=ftp_server["password"],
            base_dir=tmp_path / "bak",
            keep=2,
            **overrides,
        )
        with mock.patch.object(bftp, "datetime", wraps=bftp.datetime) as fake, mock.patch.object(
            bftp, "send_mail"
        ) as send_mail:
            fake.now.return_value = bftp.datetime(2026, 1, 1, 0, next(counter))
            assert bftp.run_job(job) is True
        return job.base_dir / job.key, send_mail

    return _run


def _fill(root, count):
    for i in range(count):
        (root / f"f{i}.txt").write_text(f"data {i}")


def _wipe(root):
    for f in root.iterdir():
        f.unlink()


def _generations(job_dir):
    return sorted(d for d in job_dir.iterdir() if d.is_dir())


def test_wiped_server_keeps_good_generations_and_warns(ftp_server, run):
    _fill(ftp_server["root"], 4)
    job_dir, _ = run()
    good = _generations(job_dir)[0]

    _wipe(ftp_server["root"])
    for _ in range(4):  # more runs than keep=2
        _, send_mail = run()
        send_mail.assert_called_once()  # despite notify_on_success=False
        assert "suspiciously small" in send_mail.call_args.args[5]

    assert len(list(good.iterdir())) == 4
    assert len(_generations(job_dir)) == 5


def test_rotation_resumes_once_the_files_are_back(ftp_server, run):
    _fill(ftp_server["root"], 4)
    run()
    _wipe(ftp_server["root"])
    run()
    run()
    _fill(ftp_server["root"], 4)
    job_dir, send_mail = run()

    send_mail.assert_not_called()
    assert len(_generations(job_dir)) == 2
    assert len(list(job_dir.glob("*.suspect"))) == 1  # markers of rotated generations are gone


def test_deleting_the_marker_confirms_the_change(ftp_server, run):
    _fill(ftp_server["root"], 4)
    run()
    _wipe(ftp_server["root"])
    _fill(ftp_server["root"], 1)
    job_dir, _ = run()
    for marker in job_dir.glob("*.suspect"):
        marker.unlink()
    job_dir, send_mail = run()

    send_mail.assert_not_called()
    assert len(_generations(job_dir)) == 2


def test_normal_changes_and_disabled_check_do_not_warn(ftp_server, run):
    _fill(ftp_server["root"], 4)
    run()
    (ftp_server["root"] / "f0.txt").unlink()
    (ftp_server["root"] / "f1.txt").unlink()
    _, send_mail = run()  # exactly 50 percent
    send_mail.assert_not_called()

    _wipe(ftp_server["root"])
    _, send_mail = run(max_shrink=100)
    send_mail.assert_not_called()
