"""Public CLI for explicit staged source updates (networking in real_sources)."""

from agh_cgk.retrieval.real_sources.source_checkout import _stage as _stage
from agh_cgk.retrieval.real_sources.source_checkout import main, prepare_source_update

__all__ = ["main", "prepare_source_update"]

if __name__ == "__main__":
    raise SystemExit(main())
