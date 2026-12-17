from __future__ import annotations

STDERR_TAIL_CHARS = 4000


class VantaError(Exception):
    """Root of all domain errors raised by Vanta."""


class ConfigurationError(VantaError, ValueError):
    pass


class LifespanStateError(VantaError, RuntimeError):
    pass


class HTTPError(VantaError):
    status_code: int = 500
    detail: str = "Internal server error"

    def __init__(self, detail: str | None = None) -> None:
        super().__init__(detail or self.detail)
        if detail:
            self.detail = detail


class BadRequestError(HTTPError):
    status_code = 400
    detail = "Bad request"


class UnauthorizedError(HTTPError):
    status_code = 401
    detail = "Unauthorized"


class ForbiddenPathError(HTTPError):
    status_code = 403
    detail = "Path is outside the allowed roots"


class NotFoundError(HTTPError):
    status_code = 404
    detail = "Not found"


class ConflictError(HTTPError):
    status_code = 409
    detail = "Conflict"


class CapabilityUnavailableError(HTTPError):
    status_code = 503
    detail = "Capability unavailable"


class FfmpegError(VantaError):
    def __init__(self, argv: list[str], returncode: int, stderr_tail: str) -> None:
        self.argv = argv
        self.returncode = returncode
        self.stderr_tail = stderr_tail[-STDERR_TAIL_CHARS:]
        last = self.stderr_tail.strip().splitlines()[-1:] or [""]
        super().__init__(f"{argv[0]} exited with {returncode}: {last[0]}")


class JobCancelled(VantaError):
    pass
