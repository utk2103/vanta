from __future__ import annotations

import io
import json
import os
import signal
import subprocess
import threading
from pathlib import Path

import pytest
from sqlalchemy import select

from app.config import AppConfig, get_config
from app.db.models import Job
from app.db.session import SessionLocal
from app.exceptions import FfmpegError, JobCancelled
from app.schemas.operations import CompressParams, CompressResult
from app.services import jobs
from app.services.ffmpeg import ProgressCb
from app.services.storage import output_path
from tests.support.fake_ops import sleep_op
from tests.support.fixtures import make_video
from vanta.cli import main


@pytest.fixture(autouse=True)
def no_tty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(""))


def _dims(path: Path) -> str:
    out = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height",
            "-of",
            "csv=p=0",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return out.stdout.strip()


def test_compress_file_to_target_size(settings: AppConfig, tmp_media_dir: Path) -> None:
    src = make_video(tmp_media_dir / "a.mp4", seconds=3, size="1280x720")
    out = tmp_media_dir / "out"
    assert main(["compress", str(src), "--max-mb", "0.5", "--out", str(out)]) == 0
    (produced,) = out.iterdir()
    assert produced.stat().st_size < 500_000
    with SessionLocal() as db:
        assert db.scalar(select(Job).where(Job.kind == "compress")).origin == "cli"  # type: ignore[union-attr]


def test_directory_without_tty_uses_default_folder(settings: AppConfig, tmp_media_dir: Path) -> None:
    root = tmp_media_dir / "root"
    make_video(root / "a.mp4", seconds=1, size="320x180")
    make_video(root / "sub" / "b.mp4", seconds=1, size="320x180")
    assert main(["compress", str(root), "--crf", "30"]) == 0
    assert (root / "compressed" / "a.mp4").is_file()
    assert (root / "compressed" / "sub" / "b.mp4").is_file()
    with SessionLocal() as db:
        parent = db.scalar(select(Job).where(Job.kind == "batch"))
        assert parent is not None and parent.origin == "cli" and parent.status == "succeeded"


def test_reframe_center_square(settings: AppConfig, tmp_media_dir: Path) -> None:
    src = make_video(tmp_media_dir / "v.mp4", seconds=2, size="720x1280")
    out = tmp_media_dir / "sq"
    assert main(["reframe", str(src), "--aspect", "1:1", "--mode", "center", "--out", str(out)]) == 0
    (produced,) = out.iterdir()
    assert _dims(produced) == "720,720"


def test_path_outside_allowed_roots(
    settings: AppConfig, tmp_path_factory: pytest.TempPathFactory, capsys: pytest.CaptureFixture[str]
) -> None:
    outside = tmp_path_factory.mktemp("outside") / "x.mp4"
    outside.write_bytes(b"")
    assert main(["compress", str(outside)]) == 1
    err = capsys.readouterr().err
    assert err.startswith("error: ") and "outside the allowed roots" in err and "Traceback" not in err


def slow_op(
    src: Path, out_dir: Path, params: CompressParams, *, progress: ProgressCb, cancel: threading.Event | None
) -> CompressResult:
    out = output_path(src, out_dir)
    try:
        while cancel is None or not cancel.wait(0.05):
            pass
        raise JobCancelled("cancelled")
    except BaseException:
        out.unlink(missing_ok=True)
        raise


def test_ctrl_c_cancels_job(settings: AppConfig, tmp_media_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(jobs.OPERATIONS, "compress", "tests.integration.test_cli:slow_op")
    src = make_video(tmp_media_dir / "a.mp4", seconds=1, size="320x180")
    out = tmp_media_dir / "out"
    threading.Timer(1.5, os.kill, (os.getpid(), signal.SIGINT)).start()
    assert main(["compress", str(src), "--out", str(out)]) == 130
    assert list(out.iterdir()) == []
    with SessionLocal() as db:
        assert db.scalar(select(Job.status)) == "cancelled"


def test_token_and_preset_list(
    settings: AppConfig, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("VANTA_API_TOKEN", "tok-123")  # an existing token: nothing is written to .env
    get_config.cache_clear()
    assert main(["token"]) == 0
    assert capsys.readouterr().out.strip() == "tok-123"
    assert main(["preset", "list"]) == 0
    assert "under-20mb" in capsys.readouterr().out


def test_analyze_creates_missing_output_folder(
    settings: AppConfig, tmp_media_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    src = make_video(tmp_media_dir / "a.mp4", seconds=2, size="320x180")
    assert main(["analyze", str(src), "--json"]) == 0
    sheet = Path(json.loads(capsys.readouterr().out)["contact_sheet"])
    assert sheet.parent == tmp_media_dir / "analysis" and sheet.is_file()


def test_folder_run_skips_other_ops_default_folders(
    settings: AppConfig, tmp_media_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_media_dir / "gen-vids"
    make_video(root / "a.mp4", seconds=1, size="320x180")
    make_video(root / "sub" / "b.mp4", seconds=1, size="320x180")
    assert main(["compress", str(root), "--crf", "35"]) == 0
    assert main(["reframe", str(root), "--aspect", "1:1", "--mode", "center"]) == 0
    assert "2/2 succeeded" in capsys.readouterr().out.splitlines()[-1]
    square = sorted(p.relative_to(root / "square") for p in (root / "square").rglob("*.mp4"))
    assert square == [Path("a.mp4"), Path("sub/b.mp4")]


class _Tty(io.StringIO):
    def isatty(self) -> bool:
        return True


def _answers(monkeypatch: pytest.MonkeyPatch, *answers: str) -> None:
    monkeypatch.setattr("sys.stdin", _Tty(""))
    it = iter(answers)
    monkeypatch.setattr("builtins.input", lambda *_: next(it))


def test_tty_prompt_empty_answer_takes_default(
    settings: AppConfig, tmp_media_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    src = make_video(tmp_media_dir / "a.mp4", seconds=1, size="320x180")
    _answers(monkeypatch, "")
    assert main(["compress", str(src), "--crf", "35"]) == 0
    assert (tmp_media_dir / "compressed" / "a.mp4").is_file()
    assert f"Output folder [{tmp_media_dir / 'compressed'}]: " in capsys.readouterr().err


def test_tty_prompt_asks_again_after_outside_path(
    settings: AppConfig,
    tmp_media_dir: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    src = make_video(tmp_media_dir / "a.mp4", seconds=1, size="320x180")
    _answers(monkeypatch, str(tmp_path_factory.mktemp("outside")), str(tmp_media_dir / "picked"))
    assert main(["compress", str(src), "--crf", "35"]) == 0
    assert (tmp_media_dir / "picked" / "a.mp4").is_file()
    assert "outside the allowed roots" in capsys.readouterr().err


def fail_on_bad(
    src: Path, out_dir: Path, params: CompressParams, *, progress: ProgressCb, cancel: threading.Event | None
) -> CompressResult:
    if src.name == "bad.mp4":
        raise FfmpegError(["ffmpeg", "-i", str(src)], 1, "boom")
    return sleep_op(src, out_dir, params, progress=progress, cancel=cancel)


def test_batch_with_a_failing_item(
    settings: AppConfig, tmp_media_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setitem(jobs.OPERATIONS, "compress", "tests.integration.test_cli:fail_on_bad")
    make_video(tmp_media_dir / "a.mp4", seconds=1, size="320x180")
    make_video(tmp_media_dir / "bad.mp4", seconds=1, size="320x180")
    assert main(["compress", str(tmp_media_dir)]) == 1
    captured = capsys.readouterr()
    assert "1/2 succeeded, 1 failed" in captured.out
    assert "bad.mp4: ffmpeg exited with 1: boom" in captured.err


def test_empty_folder(settings: AppConfig, tmp_media_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["compress", str(tmp_media_dir)]) == 0
    assert "no matching files" in capsys.readouterr().out


def test_unicode_and_spaces_in_file_name(settings: AppConfig, tmp_media_dir: Path) -> None:
    src = make_video(tmp_media_dir / "my clip (v2) ü é.mp4", seconds=1, size="320x180")
    out = tmp_media_dir / "out dir ü"
    assert main(["compress", str(src), "--crf", "35", "--out", str(out)]) == 0
    assert (out / "my clip (v2) ü é.mp4").is_file()


def test_quality_missing_input(settings: AppConfig, tmp_media_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    src = make_video(tmp_media_dir / "a.mp4", seconds=1, size="320x180")
    assert main(["quality", str(src), str(tmp_media_dir / "nope.mp4")]) == 1
    assert capsys.readouterr().err.startswith("error: No such file or directory")


def test_ctrl_c_before_run_cancels_queued_job(
    settings: AppConfig, tmp_media_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def interrupted(*_: object, **__: object) -> int:
        raise KeyboardInterrupt

    monkeypatch.setattr("vanta.cli._run", interrupted)
    src = make_video(tmp_media_dir / "a.mp4", seconds=1, size="320x180")
    assert main(["compress", str(src), "--out", str(tmp_media_dir / "o")]) == 130
    with SessionLocal() as db:
        assert db.scalar(select(Job.status)) == "cancelled"
