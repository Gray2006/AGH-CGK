"""Compatibility entrypoint; lightweight hosts can use cognitive.host_word."""

from ..cognitive.host_word import PROTOCOL, lookup, main

__all__ = ["PROTOCOL", "lookup", "main"]

if __name__ == "__main__":
    raise SystemExit(main())
