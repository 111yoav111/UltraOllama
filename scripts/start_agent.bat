@echo off
rem Start a helper (ultraollama agent): start_agent.bat --hub 192.168.1.10
rem Uses .venv if it exists, else ultraollama on PATH.
set "HERE=%~dp0.."
if exist "%HERE%\.venv\Scripts\ultraollama.exe" (
    "%HERE%\.venv\Scripts\ultraollama.exe" agent %*
) else (
    ultraollama agent %*
)
