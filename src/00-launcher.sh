#!/usr/bin/env bash
# Ubuntu 22.04: Bash entry point with an embedded Python image-processing engine.
# Put together from src/ by `make build`: change it there, not here.
set -euo pipefail

python_bin="${PAPER_EXORCIST_PYTHON:-/usr/bin/python3}"
if ! command -v "$python_bin" >/dev/null 2>&1; then
    case "${PAPER_EXORCIST_LANG:-${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}}" in
        tr* | TR*) printf 'Hata: Python bulunamadı: %s\nKurulum: ' "$python_bin" >&2 ;;
        *) printf 'Error: Python not found: %s\nInstall: ' "$python_bin" >&2 ;;
    esac
    printf 'sudo apt install python3 python3-opencv python3-pil python3-reportlab\n' >&2
    exit 127
fi

exec "$python_bin" - "$@" <<'PYTHON'
