"""Allow running Resumeio via `python -m resumeio`."""

from resumeio.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
