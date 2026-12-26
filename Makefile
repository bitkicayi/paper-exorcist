PREFIX ?= $(HOME)/.local
BIN := $(DESTDIR)$(PREFIX)/bin/paper-exorcist
MAN := $(DESTDIR)$(PREFIX)/share/man
# bash-completion loads this on the first <Tab>; no .bashrc edits needed.
COMPLETION := $(DESTDIR)$(PREFIX)/share/bash-completion/completions/paper-exorcist
# Everything follows PREFIX, so a trial `make install PREFIX=/tmp/x` never touches
# the real menu. Files reads ~/.local/share/nautilus/scripts, the default here.
NAUTILUS_DIR ?= $(PREFIX)/share/nautilus/scripts
NAUTILUS_SCRIPTS := "$(DESTDIR)$(NAUTILUS_DIR)/Exorcise to PDF" "$(DESTDIR)$(NAUTILUS_DIR)/Exorcise to PDF (scan)" \
	"$(DESTDIR)$(NAUTILUS_DIR)/Exorcise to Word" "$(DESTDIR)$(NAUTILUS_DIR)/Exorcise a book"

# Optional, about 250 MB: two neural networks that find formulas and read them, and
# the runtime they need, kept in a folder of their own. Pinned and checked, because
# they come from somebody else's shelf. Uninstall takes them away too.
FORMULAS := $(DESTDIR)$(PREFIX)/share/paper-exorcist/formulas
FORMULA_SITE ?= https://huggingface.co/breezedeus
FINDER := $(FORMULA_SITE)/pix2text-mfd-1.5/resolve/f470a885e0fca1d3d2bfa2a54991db7ae01f1861
READER := $(FORMULA_SITE)/pix2text-mfr-1.5/resolve/1cef9f0bdcd6a4c63df7de1311fb0894593340cc
PYTHON ?= /usr/bin/python3

# `make deb`: a package that brings what it needs along. apt installs it.
VERSION = $(shell sed -n 's/^VERSION = "\(.*\)"/\1/p' src/10-settings.py)
DEB_DIR ?= .

.PHONY: build install install-nautilus install-formulas uninstall deb lint test demo

# One file to download and run, many to work on.
build:
	python3 src/build.py

install: build
	install -Dm755 paper-exorcist.sh $(BIN)
	install -Dm644 man/paper-exorcist.1 $(MAN)/man1/paper-exorcist.1
	install -Dm644 man/tr/paper-exorcist.1 $(MAN)/tr/man1/paper-exorcist.1
	install -Dm644 completion/paper-exorcist.bash $(COMPLETION)
	@case ":$$PATH:" in *":$(PREFIX)/bin:"*) ;; *) echo "note: $(PREFIX)/bin is not in PATH yet";; esac

# Right-click menu in Files: Scripts → Exorcise to PDF / to PDF (scan) / to Word / a book.
install-nautilus: install
	for script in $(NAUTILUS_SCRIPTS); do install -Dm755 nautilus/exorcise-to-pdf "$$script"; done

install-formulas:
	mkdir -p "$(FORMULAS)"
	curl -fL --retry 2 -o "$(FORMULAS)/finder.onnx" "$(FINDER)/pix2text-mfd-1.5.onnx"
	curl -fL --retry 2 -o "$(FORMULAS)/encoder.onnx" "$(READER)/encoder_model.onnx"
	curl -fL --retry 2 -o "$(FORMULAS)/decoder.onnx" "$(READER)/decoder_model.onnx"
	curl -fL --retry 2 -o "$(FORMULAS)/tokenizer.json" "$(READER)/tokenizer.json"
	cd "$(FORMULAS)" && printf '%s  %s\n' \
		40d4fc852d99bcbf25a9478897d2f49fbbb8f7fdd6569c088cd1c31386293bd7 finder.onnx \
		080a3f660f08bc9ebcacdd96e34be6b6400f8c7e62d7cd0dd8251badc37f610b encoder.onnx \
		917deb98e91a0453c5f234f58a0f32f9fb037de8527c7eb4ed394daf9e692f2a decoder.onnx \
		4ffbeb2143e6a38324bb6111b7a8109530d38a076a8439aa5777535f0a32758a tokenizer.json \
		| sha256sum -c - || { rm -f *.onnx tokenizer.json; echo "a download is damaged; try again"; exit 1; }
	$(PYTHON) -m pip install --quiet --no-deps --only-binary :all: --upgrade \
		--target "$(FORMULAS)/python" onnxruntime

# Files looks for scripts only in a person's own folder, so the package just carries them along.
deb:
	stage="$$(mktemp -d)" && chmod 755 "$$stage" && \
	$(MAKE) --no-print-directory install-nautilus DESTDIR="$$stage" PREFIX=/usr NAUTILUS_DIR=/usr/share/paper-exorcist/scripts >/dev/null && \
	gzip -9n "$$stage/usr/share/man/man1/paper-exorcist.1" "$$stage/usr/share/man/tr/man1/paper-exorcist.1" && \
	install -Dm644 LICENSE "$$stage/usr/share/doc/paper-exorcist/copyright" && \
	size="$$(du -sk "$$stage" | cut -f1)" && install -d "$$stage/DEBIAN" && \
	sed "s/@VERSION@/$(VERSION)/; s/@SIZE@/$$size/" debian-control >"$$stage/DEBIAN/control" && \
	dpkg-deb --root-owner-group --build "$$stage" "$(DEB_DIR)/paper-exorcist_$(VERSION)_all.deb"

uninstall:
	rm -f $(BIN) $(NAUTILUS_SCRIPTS) $(COMPLETION) \
		$(MAN)/man1/paper-exorcist.1 $(MAN)/tr/man1/paper-exorcist.1
	rm -rf "$(FORMULAS)"

# The Python engine lives in a heredoc; lint it as the file it pretends not to be.
lint:
	python3 src/build.py --check
	shellcheck paper-exorcist.sh nautilus/exorcise-to-pdf completion/paper-exorcist.bash
	sed -n "/^exec .*<<'PYTHON'$$/,/^PYTHON$$/p" paper-exorcist.sh | sed '1d;$$d' | python3 -m pyflakes

test:
	python3 -m unittest discover -s tests -v

demo:
	python3 tests/make_demo.py docs/demo.jpg
	python3 tests/make_demo_gif.py docs/demo.gif
