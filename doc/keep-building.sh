#!/usr/bin/env bash
# Live-reload docs build (replaces the old poll-and-rebuild loop):
# rebuilds on every source change and refreshes the browser automatically.
exec uv run --group docs sphinx-autobuild source build/html "$@"
