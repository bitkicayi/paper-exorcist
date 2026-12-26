# Development

`paper-exorcist.sh` is a single file so that it can be downloaded and run by itself. It is generated: the source is in `src/`, divided by topic. Change the files there and run `make build`. Do not edit `paper-exorcist.sh` directly.

| Command | Purpose |
| :--- | :--- |
| `make build` | Builds `paper-exorcist.sh` from `src/` |
| `make test` | Creates synthetic photos, runs the real script on them, and checks the results |
| `make lint` | Checks that the script matches `src/`, then runs ShellCheck and Pyflakes |
| `make deb` | Builds a package for Ubuntu and Debian. Its description and dependencies are in `debian-control` |
| `make demo` | Creates `docs/demo.jpg` and `docs/demo.gif` again |

## Requirements

- The tests need `poppler-utils`. The tests of the man pages and of tab completion also use `groff-base` and `bash-completion`, if installed.
- Linting needs `shellcheck` and `python3-pyflakes`.

GitHub Actions runs both on Ubuntu 22.04 for every push and pull request.

## Rules the tests enforce

- `paper-exorcist.sh` must match the files in `src/`.
- Every message needs a Turkish translation in `src/12-messages.py`, and unused translations are not allowed.
- Every option must appear in `--help`, in both man pages and in tab completion.

Changes are listed in [CHANGELOG.md](../CHANGELOG.md).
