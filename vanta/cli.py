"""`vanta`: runs the services directly through the job engine (origin="cli"); no server needed."""

from __future__ import annotations

import argparse
import json
import logging
import signal
import sys
import threading
from importlib.util import find_spec
from pathlib import Path
from typing import Any

from sqlalchemy import update

from app.config import ensure_api_token, get_config
from app.db.models import LOCAL_USER, Job
from app.db.session import SessionLocal
from app.exceptions import (
    BadRequestError,
    CapabilityUnavailableError,
    ForbiddenPathError,
    NotFoundError,
    VantaError,
)
from app.routes import allowed_input, allowed_output_dir, validate_params
from app.schemas.capture import CaptureParams
from app.schemas.operations import BatchRequest, CompressParams, ReframeParams
from app.services.batch import is_within
from app.services.capture import INSTALL_HINT
from app.services.jobs import create_job, execute_job, register_media
from app.services.presets import list_presets, seed_defaults
from app.services.storage import default_output_dir

EXIT_CANCELLED = 130
PROMPT_TRIES = 3
# Jobs this run created; any still queued after a Ctrl-C (before the job's own handler was installed) is cancelled.
_created: list[int] = []


def _out(text: str) -> None:
    sys.stdout.write(text + "\n")


def _err(text: str) -> None:
    sys.stderr.write(text + "\n")


def _ask(default: Path) -> str:
    sys.stderr.write(f"Output folder [{default}]: ")
    sys.stderr.flush()
    try:
        return input().strip() or str(default)
    except EOFError:  # Ctrl-D at the prompt
        raise BadRequestError("No output folder given") from None


def _out_dir(out: str | None, default: Path) -> Path:
    """Spec §12: the output folder is asked on every run (on a TTY; otherwise the default is used).
    A folder outside the allowed roots is asked again, up to PROMPT_TRIES answers."""
    if out is not None:
        return allowed_output_dir(out)
    if not sys.stdin.isatty():
        return allowed_output_dir(str(default))
    for _ in range(PROMPT_TRIES - 1):
        try:
            return allowed_output_dir(_ask(default))
        except ForbiddenPathError as exc:
            _err(f"error: {exc}")
    return allowed_output_dir(_ask(default))


def _default_out(src: Path, op: str, aspect: str | None = None) -> Path:
    # A folder input's default is that op's folder inside it (outputs mirror its subfolders); a file's sits beside it.
    base = src / "_" if src.is_dir() else src
    return default_output_dir(base, op, data_dir=get_config().data_dir, aspect=aspect)


def _existing(path: str) -> Path:
    src = allowed_input(path)
    if not src.exists():
        raise NotFoundError(f"No such file or directory: {src}")
    return src


def _summary(result: dict[str, Any]) -> str:
    if not result["total"]:
        return f"no matching files ({result['skipped']} skipped)"
    return f"{result['succeeded']}/{result['total']} succeeded, {result['failed']} failed, {result['skipped']} skipped"


def _report(kind: str, result: dict[str, Any]) -> str:
    if kind == "analyze":
        counts = ", ".join(f"{k}: {len(result[k])}" for k in ("scenes", "black", "freeze", "silence"))
        return f"{counts}\ncontact sheet: {result['contact_sheet']}"
    if kind == "preset":
        return "\n".join(s.get("output") or s.get("contact_sheet", "") for s in result["steps"])
    if kind == "quality":
        return json.dumps(result, indent=2)
    return str(result["output"])


def _run(job_id: int, *, as_json: bool = False) -> int:
    """Runs the job on a thread so Ctrl-C can set the cancel event; progress is one updating stderr line."""
    cancel = threading.Event()
    worker = threading.Thread(target=execute_job, args=(job_id, SessionLocal, cancel), daemon=True)
    # Ctrl-C only sets the event: a KeyboardInterrupt raised mid-query could leave a stale pooled DB snapshot.
    previous = signal.signal(signal.SIGINT, lambda *_: cancel.set())
    worker.start()
    try:
        while worker.is_alive():
            worker.join(0.5)
            with SessionLocal() as db:
                job = db.get(Job, job_id)
                if job is not None:
                    state = "cancelling" if cancel.is_set() else job.status
                    sys.stderr.write(f"\r{job.kind} #{job_id} {state:<10} {job.progress:4.0%}")
                    sys.stderr.flush()
    finally:
        signal.signal(signal.SIGINT, previous)
    sys.stderr.write("\n")
    with SessionLocal() as db:
        job = db.get(Job, job_id)
        assert job is not None
        result: dict[str, Any] = job.result or {}
        if job.status == "cancelled":
            _err("cancelled")
            return EXIT_CANCELLED
        for failure in result.get("failures", []):
            _err(f"error: {failure['path']}: {failure['error']}")
        if job.kind == "batch" and "total" in result and not as_json:
            _out(_summary(result))
        if job.status != "succeeded":
            _err(f"error: {job.error}")
            return 1
        if as_json:
            _out(json.dumps(result, indent=2))
        elif job.kind != "batch":
            _out(_report(job.kind, result))
        return 0


def _new_job(kind: str, params: dict[str, Any], media_id: int | None, out_dir: Path | None) -> int:
    with SessionLocal() as db:
        job = create_job(
            db,
            user_id=LOCAL_USER,
            kind=kind,
            params=params,
            input_media_id=media_id,
            output_dir=str(out_dir) if out_dir else None,
            origin="cli",
        )
        _created.append(job.id)
        return job.id


def _media(path: Path) -> int:
    with SessionLocal() as db:
        return register_media(db, user_id=LOCAL_USER, path=path, source="path").id


def _op(
    kind: str,
    path: str,
    params: dict[str, Any],
    out: str | None,
    *,
    aspect: str | None = None,
    preset_id: int | None = None,
    as_json: bool = False,
) -> int:
    """One file -> one job; a directory -> a batch parent whose children run inline (run_batch, submit=None)."""
    src = _existing(path)
    out_dir = _out_dir(out, _default_out(src, kind, aspect))
    if not src.is_dir():
        return _run(_new_job(kind, params, _media(src), out_dir), as_json=as_json)
    if is_within(src, out_dir):
        raise BadRequestError("The output folder must not be the input folder or contain it")
    req = BatchRequest.model_validate(
        {"root": str(src), "op": kind, "params": params, "preset_id": preset_id, "output_dir": str(out_dir)}
    )
    return _run(_new_job("batch", req.model_dump(mode="json"), None, out_dir), as_json=as_json)


def _compress(a: argparse.Namespace) -> int:
    if a.crf is not None:
        raw: dict[str, Any] = {"mode": "crf", "crf": a.crf}
    elif a.kbps is not None:
        raw = {"mode": "bitrate", "video_kbps": a.kbps}
    else:
        raw = {"mode": "target_size", "max_mb": a.max_mb}
    return _op("compress", a.path, validate_params(CompressParams, raw | {"codec": a.codec}), a.out)


def _reframe(a: argparse.Namespace) -> int:
    params = validate_params(ReframeParams, {"aspect": a.aspect, "mode": a.mode})
    return _op("reframe", a.path, params, a.out, aspect=a.aspect)


def _analyze(a: argparse.Namespace) -> int:
    return _op("analyze", a.path, {}, a.out, as_json=a.json)


def _quality(a: argparse.Namespace) -> int:
    ref, dist = _media(_existing(a.ref)), _media(_existing(a.dist))
    return _run(_new_job("quality", {"reference_media_id": ref}, dist, None))


def _capture(a: argparse.Namespace) -> int:
    if find_spec("playwright") is None:
        raise CapabilityUnavailableError(INSTALL_HINT)
    raw: dict[str, Any] = {"url": a.url, "duration_s": a.duration, "fps": a.fps}
    if a.size:
        w, sep, h = a.size.lower().partition("x")
        if not (sep and w.isdigit() and h.isdigit()):
            raise BadRequestError(f"--size must be WxH, e.g. 1080x1920, not {a.size!r}")
        raw |= {"width": int(w), "height": int(h)}
    params = validate_params(CaptureParams, {k: v for k, v in raw.items() if v is not None})
    out_dir = _out_dir(a.out, get_config().data_dir / "outputs")
    return _run(_new_job("capture", params, None, out_dir))


def _preset(a: argparse.Namespace) -> int:
    with SessionLocal() as db:
        seed_defaults(db, LOCAL_USER)
        presets = {p.name: (p.id, p.steps) for p in list_presets(db, LOCAL_USER)}
    if a.preset_cmd == "list":
        for name, (_, steps) in presets.items():
            _out(f"{name}: " + " -> ".join(s["op"] for s in steps))
        return 0
    if a.name not in presets:
        raise NotFoundError(f"Preset {a.name!r} not found; see `vanta preset list`")
    preset_id, steps = presets[a.name]
    return _op("preset", a.path, {"preset_id": preset_id, "steps": steps}, a.out, preset_id=preset_id)


def _serve(a: argparse.Namespace) -> int:
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=a.port)
    return 0


def _token(_: argparse.Namespace) -> int:
    _out(ensure_api_token())
    return 0


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="vanta",
        description="Vanta: local ffmpeg video workbench. Inputs must be under the allowed roots "
        "(VANTA_ALLOWED_ROOTS) and are never modified.",
        epilog="Exit codes: 0 every job succeeded, 1 any failure, 130 Ctrl-C.",
    )
    sub = p.add_subparsers(dest="cmd", required=True)
    path_help = "A video file, or a folder to process every video in it (recursively)."
    out_help = (
        "Output folder (under the allowed roots or DATA_DIR/outputs). Omitted: asked on a TTY, else the default: "
        "a file input -> a folder next to it named after the op (e.g. gen-vids/square/); a folder input -> that "
        "op's folder inside it, mirroring subfolders."
    )

    c = sub.add_parser("compress", help="Compress to a target size, CRF or bitrate.")
    c.add_argument("path", help=path_help)
    mode = c.add_mutually_exclusive_group()
    mode.add_argument("--max-mb", type=float, default=20, help="Target size in MB (default 20).")
    mode.add_argument("--crf", type=int, help="Constant quality, 0-51.")
    mode.add_argument("--kbps", type=int, help="Video bitrate in kbit/s.")
    c.add_argument("--codec", choices=["h264", "h265"], default="h264", help="Video codec (default h264).")
    c.add_argument("--out", help=out_help)
    c.set_defaults(func=_compress)

    r = sub.add_parser("reframe", help="Reframe to another aspect ratio (face-aware with --mode smart).")
    r.add_argument("path", help=path_help)
    r.add_argument("--aspect", required=True, choices=["1:1", "4:5", "9:16", "16:9"], help="Target aspect ratio.")
    r.add_argument(
        "--mode",
        choices=["smart", "center", "pad"],
        default="smart",
        help="smart: crop that follows faces per scene; center: centre crop; pad: fit with bars (default smart).",
    )
    r.add_argument("--out", help=out_help)
    r.set_defaults(func=_reframe)

    an = sub.add_parser("analyze", help="Scenes, black/freeze/silence, loudness and a contact sheet.")
    an.add_argument("path", help=path_help)
    an.add_argument("--json", action="store_true", help="Print the full result as JSON.")
    an.add_argument("--out", help=out_help + " Holds the contact sheet.")
    an.set_defaults(func=_analyze)

    q = sub.add_parser("quality", help="Compare a distorted video against its reference (VMAF or SSIM/PSNR).")
    q.add_argument("ref", help="Reference (original) video.")
    q.add_argument("dist", help="Distorted (processed) video.")
    q.set_defaults(func=_quality)

    cap = sub.add_parser("capture", help="Record a web page with headless Chromium.")
    cap.add_argument("url", help="http(s) page to record.")
    cap.add_argument("--size", help="Viewport WxH (default 1280x720).")
    cap.add_argument("--duration", type=float, help="Seconds to record (default 10).")
    cap.add_argument("--fps", type=int, help="Frames per second (default 30).")
    cap.add_argument(
        "--out",
        help="Output folder (under the allowed roots or DATA_DIR/outputs). Omitted: asked on a TTY, "
        "else DATA_DIR/outputs.",
    )
    cap.set_defaults(func=_capture)

    pr = sub.add_parser("preset", help="List or run saved presets.")
    pr_sub = pr.add_subparsers(dest="preset_cmd", required=True)
    pr_sub.add_parser("list", help="List presets.")
    run = pr_sub.add_parser("run", help="Run a preset on a file or folder.")
    run.add_argument("name", help="Preset name (see `vanta preset list`).")
    run.add_argument("path", help=path_help)
    run.add_argument("--out", help=out_help)
    pr.set_defaults(func=_preset)

    s = sub.add_parser("serve", help="Run the API server on 127.0.0.1.")
    s.add_argument("--port", type=int, default=8000, help="Port (default 8000).")
    s.set_defaults(func=_serve)

    sub.add_parser("token", help="Print the API token, generating one into .env if missing.").set_defaults(func=_token)
    return p


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    # Alembic logs INFO on import and on every migration run: noise on a CLI's stderr.
    logging.getLogger("alembic").setLevel(logging.WARNING)
    from app.db.migrate import init_db

    _created.clear()
    try:
        init_db()
        code: int = args.func(args)
        return code
    except VantaError as exc:
        _err(f"error: {exc}")
        return 1
    except KeyboardInterrupt:
        if _created:
            with SessionLocal() as db:
                db.execute(update(Job).where(Job.id.in_(_created), Job.status == "queued").values(status="cancelled"))
                db.commit()
        return EXIT_CANCELLED


if __name__ == "__main__":
    raise SystemExit(main())
