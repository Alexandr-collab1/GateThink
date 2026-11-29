"""Entry point for the packaged app (PyInstaller needs a plain script, not `python -m`)."""

from tollgate.__main__ import main

raise SystemExit(main())
