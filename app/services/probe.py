from __future__ import annotations

from pathlib import Path
from typing import Any

from app.schemas.media import AudioStream, ProbeResult, VideoStream
from app.services.ffmpeg import ffprobe_json


def _int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _fps(stream: dict[str, Any]) -> float:
    for key in ("avg_frame_rate", "r_frame_rate"):
        num, _, den = str(stream.get(key, "0/0")).partition("/")
        try:
            if float(den or 1):
                return float(num) / float(den or 1)
        except ValueError:
            continue
    return 0.0


def _rotation(stream: dict[str, Any]) -> int:
    for side in stream.get("side_data_list", []):
        if "rotation" in side:
            return round(float(side["rotation"])) % 360
    return (_int(stream.get("tags", {}).get("rotate")) or 0) % 360


def _float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _last_packet_end(path: Path) -> float:
    """End time of the last video packet: MediaRecorder/piped webm has no Duration element and no cues to seek
    by, so every packet header is read (no decoding)."""
    data = ffprobe_json(path, "-select_streams", "v:0", "-show_entries", "packet=pts_time,duration_time")
    ends = [_float(p.get("pts_time")) + _float(p.get("duration_time")) for p in data.get("packets", [])]
    return max(ends, default=0.0)


def probe(path: Path) -> ProbeResult:
    data = ffprobe_json(path)
    fmt = data.get("format", {})
    streams = data.get("streams", [])
    v = next(
        (s for s in streams if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")),
        None,
    )
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)

    video = None
    if v is not None:
        rotation = _rotation(v)
        w, h = int(v.get("width", 0)), int(v.get("height", 0))
        if rotation % 180 == 90:
            w, h = h, w
        video = VideoStream(
            codec=v.get("codec_name", ""),
            width=w,
            height=h,
            fps=_fps(v),
            pix_fmt=v.get("pix_fmt", ""),
            rotation=rotation,
        )
    audio = None
    if a is not None:
        audio = AudioStream(
            codec=a.get("codec_name", ""),
            sample_rate=_int(a.get("sample_rate")) or 0,
            channels=_int(a.get("channels")) or 0,
            bit_rate=_int(a.get("bit_rate")),
        )
    duration = _float(fmt.get("duration"))
    if duration <= 0 and video is not None:
        duration = _last_packet_end(path)  # e.g. MediaRecorder webm without a duration header
    return ProbeResult(
        path=str(path),
        duration_s=duration,
        size_bytes=_int(fmt.get("size")) or path.stat().st_size,
        format_name=fmt.get("format_name", ""),
        bit_rate=_int(fmt.get("bit_rate")),
        video=video,
        audio=audio,
    )
