"""Explicit opt-in for local repetition metrics. No global overrides."""

from . import quality

try:
    import cgk_metrics as _native
except (ImportError, OSError):
    _native = None


def available() -> bool:
    return (
        getattr(_native, "API_VERSION", None) == 1
        and callable(getattr(_native, "echo_score", None))
        and callable(getattr(_native, "history_score", None))
    )


def _echo(query, reply):
    if type(query) is str and type(reply) is str and len(query) + len(reply) <= 4 << 20:
        try:
            value = _native.echo_score(query, reply.lower())
            if type(value) is float and 0 <= value <= 1:
                return round(value, 4)
        except (TypeError, ValueError, OverflowError, RuntimeError):
            pass
    return quality.echo_rate(query, reply)


def _history(reply, recent):
    if type(reply) is str and type(recent) is list:
        try:
            value = _native.history_score(reply, recent)
            if type(value) is float and 0 <= value <= 1:
                return round(value, 4)
        except (TypeError, ValueError, OverflowError, RuntimeError):
            pass
    return quality.overlap_with_previous(reply, recent)


class RustQualityChecker(quality.DialogueQualityChecker):
    """Use the v1 extension when available and fall back on unsupported inputs."""

    @staticmethod
    def _metrics():
        return (_echo, _history) if available() else quality.DialogueQualityChecker._metrics()
