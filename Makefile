PREFIX ?= $(HOME)/.local
BIN := $(DESTDIR)$(PREFIX)/bin/paper-exorcist
MAN := $(DESTDIR)$(PREFIX)/share/man
# bash-completion loads this on the first <Tab>; no .bashrc edits needed.
COMPLETION := $(DESTDIR)$(PREFIX)/share/bash-completion/completions/paper-exorcist
# Everything follows PREFIX, so a trial `make install PREFIX=/tmp/x` never touches
# the real menu. Files reads ~/.local/share/nautilus/scripts, the default here.
NAUTILUS_DIR ?= $(PREFIX)/share/nautilus/scripts
NAUTILUS_SCRIPTS := "$(DESTDIR)$(NAUTILUS_DIR)/Exorcise to PDF" "$(DESTDIR)$(NAUTILUS_DIR)/Exorcise to PDF (scan)"

.PHONY: install install-nautilus uninstall lint test demo

install:
	install -Dm755 paper-exorcist.sh $(BIN)
	install -Dm644 man/paper-exorcist.1 $(MAN)/man1/paper-exorcist.1
	install -Dm644 man/tr/paper-exorcist.1 $(MAN)/tr/man1/paper-exorcist.1
	install -Dm644 completion/paper-exorcist.bash $(COMPLETION)
	@case ":$$PATH:" in *":$(PREFIX)/bin:"*) ;; *) echo "note: $(PREFIX)/bin is not in PATH yet";; esac

# Right-click menu in Files: Scripts → Exorcise to PDF / Exorcise to PDF (scan).
install-nautilus: install
	for script in $(NAUTILUS_SCRIPTS); do install -Dm755 nautilus/exorcise-to-pdf "$$script"; done

uninstall:
	rm -f $(BIN) $(NAUTILUS_SCRIPTS) $(COMPLETION) \
		$(MAN)/man1/paper-exorcist.1 $(MAN)/tr/man1/paper-exorcist.1

# The Python engine lives in a heredoc; lint it as the file it pretends not to be.
lint:
	shellcheck paper-exorcist.sh nautilus/exorcise-to-pdf completion/paper-exorcist.bash
	sed -n "/^exec .*<<'PYTHON'$$/,/^PYTHON$$/p" paper-exorcist.sh | sed '1d;$$d' | python3 -m pyflakes

test:
	python3 -m unittest discover -s tests -v

demo:
	python3 tests/make_demo.py docs/demo.jpg
	python3 tests/make_demo_gif.py docs/demo.gif
