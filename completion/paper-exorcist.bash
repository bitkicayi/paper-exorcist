# shellcheck shell=bash
# Tab completion for paper-exorcist. `make install` puts it where bash-completion
# finds it on its own (~/.local/share/bash-completion/completions/paper-exorcist).

_paper_exorcist() {
    # shellcheck disable=SC2034  # words and cword are filled in by _init_completion
    local cur prev words cword split
    _init_completion -s || return

    case $prev in
        -o | --output)
            _filedir '@(pdf|docx|md|tex)'
            return
            ;;
        --debug-dir | --book)
            _filedir -d
            return
            ;;
        --mode)
            mapfile -t COMPREPLY < <(compgen -W "color gray bw scan" -- "$cur")
            return
            ;;
        --compression)
            mapfile -t COMPREPLY < <(compgen -W "auto lossless jpeg" -- "$cur")
            return
            ;;
        --rotate)
            mapfile -t COMPREPLY < <(compgen -W "0 90 180 270 auto" -- "$cur")
            return
            ;;
        --paper)
            mapfile -t COMPREPLY < <(compgen -W "a4 letter image" -- "$cur")
            return
            ;;
        --ocr-psm)
            mapfile -t COMPREPLY < <(compgen -W "3 4 6 11" -- "$cur")
            return
            ;;
        --ocr-preprocess)
            mapfile -t COMPREPLY < <(compgen -W "scan none" -- "$cur")
            return
            ;;
        --ocr-lang)
            # tur+eng: complete the part after the last plus, keep the rest.
            local done="" languages
            [[ $cur == *+* ]] && done="${cur%+*}+"
            languages="$(tesseract --list-langs 2>/dev/null | tail -n +2 | grep -vx osd)"
            mapfile -t COMPREPLY < <(compgen -P "$done" -W "$languages" -- "${cur##*+}")
            return
            ;;
        -j | --jobs | --min-area | --jpeg-quality | --dpi | --margin-mm | --zip-max-mb | \
            --zip-max-files | --ocr-timeout | --crop)
            # A number the user knows better than any guess.
            return
            ;;
    esac
    $split && return

    if [[ $cur == -* ]]; then
        mapfile -t COMPREPLY < <(compgen -W "-h --help -o --output -r --recursive -f --force
            -j --jobs -k --keep-going --book --check --reread --debug-dir --crop --no-auto-crop --strict --split --no-dewarp --min-area
            --mode --compression --jpeg-quality --rotate --paper --dpi --margin-mm
            --zip-max-mb --zip-max-files --ocr --no-ocr --ocr-lang --ocr-psm
            --ocr-preprocess --ocr-timeout --no-formulas --no-figures --no-colors --contents --version" -- "$cur")
        return
    fi

    # Photos, archives and the folders that might hold them.
    _filedir '@(png|jpg|jpeg|webp|bmp|tif|tiff|heic|heif|zip)'
} &&
    complete -F _paper_exorcist paper-exorcist
