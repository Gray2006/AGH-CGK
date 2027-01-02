"""Compatibility entrypoint; lightweight hosts can use cognitive.host_context."""

from ..cognitive.host_context import PROTOCOL, lookup, main

__all__ = ["PROTOCOL", "lookup", "main"]

if __name__ == "__main__":
    raise SystemExit(main())
