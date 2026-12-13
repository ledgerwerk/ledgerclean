"""ledgerclean: safe maintenance tooling for Ledgerwerk external stores."""

try:
    from ledgerclean._version import __version__
except ModuleNotFoundError as exc:  # pragma: no cover - generated in builds
    if exc.name != "ledgerclean._version":
        raise
    __version__ = "0.0.0+unknown"

__all__ = ["__version__"]
