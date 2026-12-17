import pytest

from app.exceptions import BadRequestError
from app.services.compress import video_bitrate_kbps


def test_bitrate_math():
    assert video_bitrate_kbps(19_000_000, 10.0, 128) == 15072


def test_too_small():
    with pytest.raises(BadRequestError, match="target too small"):
        video_bitrate_kbps(10_000, 10.0, 128)
