@echo off
rem Start this PC's part of the pool: ultraollama serve (the hub, plus the gate if enabled).
rem Uses .venv if it exists, else ultraollama on PATH.
rem Extra arguments go to "ultraollama serve", e.g. --no-tui.
set "HERE=%~dp0.."
if exist "%HERE%\.venv\Scripts\ultraollama.exe" (
    "%HERE%\.venv\Scripts\ultraollama.exe" serve %*
) else (
    ultraollama serve %*
)
