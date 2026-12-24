# ---------------------------------------------------------------------------
# Formulas: find them, read them as LaTeX, write them as Word equations. The two
# neural networks are optional files; `make install-formulas` fetches them.
FORMULA_FILES = ("finder.onnx", "encoder.onnx", "decoder.onnx", "tokenizer.json")
# The finder sees the page with its long side this many pixels long.
FORMULA_PAGE_PX = (1024, 1536)
FORMULA_SCORE = 0.25
FORMULA_MAX_TOKENS = 300
# Readings less certain than this are dropped, or marked for a human to check.
FORMULA_NONSENSE = 0.5
FORMULA_DOUBT = 0.8
# In the recognized text a formula is one private-use character; its number is
# the place in the page's list of formulas.
FORMULA_MARK = 0xE000
FORMULA_MARKS = re.compile("([\ue000-\uf8ff])")
FORMULA_LIKE = re.compile(r"\(?[A-Za-z]\([^\s()]{1,3}\)(?:\W|$)")
FORMULA_CALL = re.compile(r"[A-Za-z]\([\w,+-]{1,7}\)")
TURKISH_ENDING = re.compile(r"(?:n?[ıiuü]n|y[ıiuü]|[dt][ıiuü]r|[dt][ae]n|ye|n[dt][ae]n?)[.,;:)]*")

LATEX_SYMBOLS = dict(pair.split(":", 1) for pair in (
    "alpha:α beta:β gamma:γ delta:δ epsilon:ϵ varepsilon:ε zeta:ζ eta:η theta:θ vartheta:ϑ iota:ι kappa:κ "
    "lambda:λ mu:μ nu:ν xi:ξ pi:π varpi:ϖ rho:ρ varrho:ϱ sigma:σ varsigma:ς tau:τ upsilon:υ phi:ϕ varphi:φ "
    "chi:χ psi:ψ omega:ω Gamma:Γ Delta:Δ Theta:Θ Lambda:Λ Xi:Ξ Pi:Π Sigma:Σ Upsilon:Υ Phi:Φ Psi:Ψ Omega:Ω "
    "le:≤ leq:≤ leqslant:≤ ge:≥ geq:≥ geqslant:≥ ne:≠ neq:≠ equiv:≡ approx:≈ sim:∼ simeq:≃ cong:≅ propto:∝ "
    "ll:≪ gg:≫ prec:≺ succ:≻ preceq:≼ succeq:≽ preccurlyeq:≼ succcurlyeq:≽ doteq:≐ asymp:≍ models:⊨ vdash:⊢ "
    "dashv:⊣ vDash:⊨ perp:⊥ parallel:∥ mid:∣ nmid:∤ in:∈ notin:∉ ni:∋ subset:⊂ subseteq:⊆ subsetneq:⊊ "
    "supset:⊃ supseteq:⊇ supsetneq:⊋ nsubseteq:⊈ cup:∪ cap:∩ setminus:∖ smallsetminus:∖ emptyset:∅ "
    "varnothing:∅ uplus:⊎ sqcup:⊔ sqcap:⊓ land:∧ wedge:∧ lor:∨ vee:∨ lnot:¬ neg:¬ forall:∀ exists:∃ nexists:∄ "
    "top:⊤ bot:⊥ oplus:⊕ ominus:⊖ otimes:⊗ odot:⊙ to:→ rightarrow:→ longrightarrow:⟶ leftarrow:← gets:← "
    "longleftarrow:⟵ leftrightarrow:↔ longleftrightarrow:⟷ Rightarrow:⇒ Longrightarrow:⟹ implies:⟹ "
    "Leftarrow:⇐ Leftrightarrow:⇔ Longleftrightarrow:⟺ iff:⟺ mapsto:↦ longmapsto:⟼ uparrow:↑ downarrow:↓ "
    "nearrow:↗ searrow:↘ hookrightarrow:↪ rightleftharpoons:⇌ times:× div:÷ cdot:⋅ cdotp:⋅ ast:∗ star:⋆ "
    "circ:∘ bullet:∙ pm:± mp:∓ infty:∞ partial:∂ nabla:∇ prime:′ angle:∠ triangle:△ square:□ Box:□ "
    "blacksquare:■ diamond:⋄ dagger:† ell:ℓ hbar:ℏ Re:ℜ Im:ℑ aleph:ℵ imath:ı jmath:ȷ ldots:… dots:… cdots:⋯ "
    "dotsc:… dotsb:⋯ vdots:⋮ ddots:⋱ colon:: therefore:∴ because:∵ lceil:⌈ rceil:⌉ lfloor:⌊ rfloor:⌋ "
    "langle:⟨ rangle:⟩ lbrace:{ rbrace:} lbrack:[ rbrack:] vert:| lvert:| rvert:| Vert:‖ lVert:‖ rVert:‖ "
    "backslash:∖ degree:° S:§ checkmark:✓ wp:℘ bigcirc:◯ vartriangle:△ trianglelefteq:⊴ lhd:⊲ rhd:⊳").split())
LATEX_NARY = {"sum": "∑", "prod": "∏", "coprod": "∐", "int": "∫", "iint": "∬", "iiint": "∭", "oint": "∮",
              "bigcup": "⋃", "bigcap": "⋂", "bigvee": "⋁", "bigwedge": "⋀", "bigoplus": "⨁", "bigotimes": "⨂",
              "biguplus": "⨄", "bigsqcup": "⨆"}
LATEX_FUNCTIONS = set("sin cos tan cot sec csc arcsin arccos arctan sinh cosh tanh log ln lg exp det dim ker "
                      "arg deg hom gcd lcm Pr".split())
LATEX_LIMITS = set("lim limsup liminf max min sup inf argmax argmin".split())
LATEX_ACCENTS = {"hat": "\u0302", "widehat": "\u0302", "tilde": "\u0303", "widetilde": "\u0303", "vec": "\u20d7",
                 "overrightarrow": "\u20d7", "dot": "\u0307", "ddot": "\u0308", "check": "\u030c",
                 "breve": "\u0306", "acute": "\u0301", "grave": "\u0300", "mathring": "\u030a"}
# Commands without a look of their own, and thin spaces Word sets by itself.
LATEX_IGNORED = set("displaystyle textstyle scriptstyle scriptscriptstyle limits nolimits left. right. big Big bigg "
                    "Bigg bigl bigr Bigl Bigr biggl biggr Biggl Biggr bigm Bigm hline nonumber notag boldmath rm it "
                    "bf sf tt cal normalsize small large Large , ! : ; > / hfill allowbreak protect strut null "
                    "relax thinspace negthinspace mathbin mathrel mathord mathopen mathclose mathpunct".split())
LATEX_FONTS = {"mathrm": "p", "textrm": "p", "text": "p", "textnormal": "p", "mbox": "p", "hbox": "p", "mathsf": "p",
               "textsf": "p", "mathtt": "p", "texttt": "p", "operatorname": "p", "operatorname*": "p", "mathop": "p",
               "mathbf": "b", "textbf": "b", "boldsymbol": "bi", "bm": "bi", "pmb": "bi", "mathit": "i",
               "textit": "i", "emph": "i", "mathnormal": "i"}
LATEX_ALPHABETS = {"mathbb": ("𝔸𝔹ℂ𝔻𝔼𝔽𝔾ℍ𝕀𝕁𝕂𝕃𝕄ℕ𝕆ℙℚℝ𝕊𝕋𝕌𝕍𝕎𝕏𝕐ℤ", ""),
                   "mathcal": ("𝒜ℬ𝒞𝒟ℰℱ𝒢ℋℐ𝒥𝒦ℒℳ𝒩𝒪𝒫𝒬ℛ𝒮𝒯𝒰𝒱𝒲𝒳𝒴𝒵", ""),
                   "mathfrak": ("𝔄𝔅ℭ𝔇𝔈𝔉𝔊ℌℑ𝔍𝔎𝔏𝔐𝔑𝔒𝔓𝔔ℜ𝔖𝔗𝔘𝔙𝔚𝔛𝔜ℨ", "𝔞𝔟𝔠𝔡𝔢𝔣𝔤𝔥𝔦𝔧𝔨𝔩𝔪𝔫𝔬𝔭𝔮𝔯𝔰𝔱𝔲𝔳𝔴𝔵𝔶𝔷")}
LATEX_ALPHABETS["mathscr"] = LATEX_ALPHABETS["mathcal"]
LATEX_MATRICES = {"matrix": ("", ""), "array": ("", ""), "smallmatrix": ("", ""), "aligned": ("", ""),
                  "align": ("", ""), "align*": ("", ""), "split": ("", ""), "gathered": ("", ""),
                  "pmatrix": ("(", ")"), "bmatrix": ("[", "]"), "Bmatrix": ("{", "}"), "vmatrix": ("|", "|"),
                  "Vmatrix": ("‖", "‖"), "cases": ("{", "")}
LATEX_CLOSERS = {"(": ")", "[": "]", "{": "}", "⌈": "⌉", "⌊": "⌋", "⟨": "⟩"}
LATEX_NEGATED = {"=": "≠", "∈": "∉", "≡": "≢", "⊂": "⊄", "⊆": "⊈", "∃": "∄", "∣": "∤", "∼": "≁", "≤": "≰", "≥": "≱",
                 "<": "≮", ">": "≯", "≅": "≇", "→": "↛", "⇒": "⇏"}
# Where the body of a sum ends when nothing brackets it.
LATEX_RELATIONS = set("=<>≤≥≠≡≈∼≃≅∝≪≫∈∉⊂⊆⊃⊇→⇒⇔⟹⟺↔,;+−")

# These want something on both sides.
LATEX_BINARY = LATEX_RELATIONS - set(",;−") | set("∩∪∧∨×⋅·∣∖⊕")


class LatexToWord:
    """LaTeX, as the reader writes it, to Office Math markup. Raises ValueError on
    anything unknown, so that a formula is never silently mangled."""

    def __init__(self, latex, doubtful=False, small=""):
        latex = re.sub(r"` ?`", "“", re.sub(r"' ?'|\"", "”", latex))
        self.tokens = re.findall(r"\\[A-Za-z]+\*?|\\.|\S", latex)
        self.place = 0
        self.unmatched = set()
        self.run_format = ('<w:rPr><w:rFonts w:ascii="Cambria Math" w:hAnsi="Cambria Math"/>' + small
                           + ('<w:highlight w:val="yellow"/>' if doubtful else "") + "</w:rPr>")

    def convert(self):
        result = self.row(())
        if self.place < len(self.tokens):
            raise ValueError(self.tokens[self.place])
        if not result:
            raise ValueError("empty")
        return f"<m:oMath>{result}</m:oMath>"

    def peek(self):
        return self.tokens[self.place] if self.place < len(self.tokens) else None

    def take(self, expected=None):
        token = self.peek()
        if token is None or (expected is not None and token != expected):
            raise ValueError(f"{token} instead of {expected}")
        self.place += 1
        return token

    def run(self, text, style=None):
        # Upright letters as "normal text": LibreOffice ignores the plain style.
        style = ("" if not style else "<m:rPr><m:nor/></m:rPr>" if style == "p"
                 else f'<m:rPr><m:sty m:val="{style}"/></m:rPr>')
        return f'<m:r>{style}{self.run_format}<m:t xml:space="preserve">{xml_escape(text)}</m:t></m:r>'

    def sign(self, symbol):
        """One character. '=' at the start or the end of a line has nothing on one side,
        where LibreOffice insists on operands: there it is text."""
        edge = self.place == 1 or self.place == len(self.tokens)
        return self.run("∣" if symbol == "|" else symbol, "p" if edge and symbol in LATEX_BINARY else None)

    def row(self, stops):
        """Everything up to one of the stops, which is left in place."""
        parts = []
        while self.peek() is not None and self.peek() not in stops:
            parts.append(self.scripted(stops))
        return self.joined("".join(parts))

    def joined(self, xml):
        # Neighboring plain letters become one run, as if typed together.
        start, stop = f'<m:r>{self.run_format}<m:t xml:space="preserve">', "</m:t></m:r>"
        return re.sub(f"(?:{re.escape(start)}[^<]*{stop}){{2,}}",
                      lambda runs: start + runs.group().replace(start, "").replace(stop, "") + stop, xml)

    def group(self):
        """A braced argument, or the single token that stands for one."""
        while self.peek() in ("\\,", "\\!", "\\:", "\\;", "\\displaystyle", "\\textstyle"):
            self.take()
        if self.peek() == "{":
            self.take()
            content = self.row(("}",))
            self.take("}")
            return content
        return self.atom(())[0]

    def raw_group(self):
        """The text of a braced argument, for names and column layouts."""
        self.take("{")
        depth, words = 1, []
        while depth:
            token = self.take()
            depth += (token == "{") - (token == "}")
            if depth and token not in "{}":
                words.append({"\\ ": " ", "~": " ", "\\quad": " ", "\\,": " "}.get(token, token))
        return "".join(words)

    def scripts(self):
        below = above = ""
        while self.peek() in ("^", "_", "\\limits", "\\nolimits", "'"):
            token = self.take()
            if token == "_":
                below += self.group()
            elif token == "^":
                above += self.group()
            elif token == "'":
                above += self.run("′")
        return below, above

    def scripted(self, stops):
        base, kind = self.atom(stops)
        below, above = self.scripts()
        return self.with_scripts(base, kind, below, above, stops)

    def with_scripts(self, base, kind, below, above, stops):
        # LibreOffice looks for operands around a lone sign, as in the set Z+.
        lone = re.escape(self.run("\0")).replace("\0", "([+−∗×⋅=])")
        below, above = (re.sub(f"^{lone}$", lambda sign: self.run(sign.group(1), "p"), script)
                        for script in (below, above))
        if kind == "nary" and base not in "∑∏∐∫∬∭∮":
            # It cannot draw big unions either, so those are a sign with limits.
            base, kind = self.run(base, "p"), "limit"
        if kind == "nary":
            # Word wants to know what is summed: up to the next relation or stop.
            body = []
            while (self.peek() is not None and self.peek() not in stops
                   and self.peek() not in LATEX_CLOSERS.values() and self.peek() not in ("\\}", "\\right", "&", "\\\\")
                   and LATEX_SYMBOLS.get(self.peek()[1:], self.peek().replace("-", "−")) not in LATEX_RELATIONS):
                body.append(self.scripted(stops))
            place = "subSup" if base in "∫∬∭∮" else "undOvr"
            return (f'<m:nary><m:naryPr><m:chr m:val="{base}"/><m:limLoc m:val="{place}"/>'
                    + ("" if below else '<m:subHide m:val="1"/>') + ("" if above else '<m:supHide m:val="1"/>')
                    + f"</m:naryPr><m:sub>{below}</m:sub><m:sup>{above}</m:sup>"
                      f"<m:e>{self.joined(''.join(body))}</m:e></m:nary>")
        if kind == "limit":
            if below:
                base = f"<m:limLow><m:e>{base}</m:e><m:lim>{below}</m:lim></m:limLow>"
            if above:
                base = f"<m:limUpp><m:e>{base}</m:e><m:lim>{above}</m:lim></m:limUpp>"
            return base
        if below and above:
            return f"<m:sSubSup><m:e>{base}</m:e><m:sub>{below}</m:sub><m:sup>{above}</m:sup></m:sSubSup>"
        if below:
            return f"<m:sSub><m:e>{base}</m:e><m:sub>{below}</m:sub></m:sSub>"
        if above:
            return f"<m:sSup><m:e>{base}</m:e><m:sup>{above}</m:sup></m:sSup>"
        return base

    def delimited(self, opening, closing, content):
        return (f'<m:d><m:dPr><m:begChr m:val="{xml_escape(opening)}"/><m:endChr m:val="{xml_escape(closing)}"/>'
                f"</m:dPr><m:e>{content}</m:e></m:d>")

    def delimiter(self):
        token = self.take()
        if token == ".":
            return ""
        if token == "\\|":
            return "‖"
        return LATEX_SYMBOLS.get(token[1:], token[1:]) if token.startswith("\\") else token

    def bracket(self, opening, stops):
        """A plain bracket: tall contents or an exponent need one that grows."""
        start = self.place
        closing = LATEX_CLOSERS[opening]
        names = ("\\}", "\\rbrace") if opening == "{" else (
            closing, *("\\" + name for name, symbol in LATEX_SYMBOLS.items() if symbol == closing))
        if start not in self.unmatched:
            try:
                content = self.row((*names, *stops, "}", "&", "\\\\", "\\right"))
                if self.peek() in names:
                    self.take()
                    if self.peek() in ("^", "_") or re.search("<m:(f|nary|m|limLow|rad)>", content):
                        return self.delimited(opening, closing, content)
                    return self.joined(self.run(opening) + content + self.run(closing))
            except ValueError:
                pass
            # Each lone bracket is tried once, or a row of them would take forever.
            self.unmatched.add(start)
        self.place = start
        # As text: [0, 1) is fine in Word, but LibreOffice insists on pairs.
        return self.run(opening, "p")

    def matrix(self, name):
        opening, closing = LATEX_MATRICES[name]
        if name == "array":
            if self.peek() == "[":
                while self.take() != "]":
                    pass
            self.raw_group()
        rows = [[]]
        while True:
            rows[-1].append(self.row(("&", "\\\\", "\\end")))
            token = self.take()
            if token == "\\end":
                self.raw_group()
                break
            if token == "\\\\":
                rows.append([])
        if len(rows) > 1 and not any(rows[-1]):
            rows.pop()
        width = max(map(len, rows))
        side = "left" if name in ("cases", "aligned", "align", "align*", "split") else "center"
        table = (f'<m:m><m:mPr><m:mcs><m:mc><m:mcPr><m:count m:val="{width}"/><m:mcJc m:val="{side}"/>'
                 "</m:mcPr></m:mc></m:mcs></m:mPr>"
                 + "".join("<m:mr>" + "".join(f"<m:e>{cell}</m:e>" for cell in row + [""] * (width - len(row)))
                           + "</m:mr>" for row in rows) + "</m:m>")
        return self.delimited(opening, closing, table) if opening or closing else table

    def atom(self, stops):
        """One building block and what its scripts mean: 'nary', 'limit' or None."""
        token = self.take()
        if token == "{":
            # {\sum} is still a sum, and ^ or _ after it still are its bounds.
            start = self.place
            inner, kind = self.atom(("}",)) if self.peek() not in ("}", None) else ("", None)
            if kind and self.peek() == "}":
                self.take()
                return inner, kind
            self.place = start
            content = self.row(("}",))
            self.take("}")
            return content, None
        if token in ("^", "_"):
            # A script with nothing before it: {}^{n}C.
            self.place -= 1
            return self.run("\u200b"), None
        if token in ("}", "&") or token == "\\\\":
            raise ValueError(token)
        if token in "([":
            return self.bracket(token, stops), None
        if token in ")]":
            return self.run(token, "p"), None
        if not token.startswith("\\"):
            return self.sign({"-": "−", "*": "∗", "'": "′", "~": " "}.get(token, token)), None
        return self.command(token[1:], stops)

    def command(self, name, stops):
        if name in LATEX_IGNORED:
            return "", None
        if name in ("quad", "qquad"):
            return self.run("\u2003" * (1 + (name == "qquad"))), None
        if name in (" ", "enspace", "enskip"):
            return self.run(" "), None
        if name in ("lbrace", "{", "lceil", "lfloor", "langle"):
            return self.bracket("{" if name == "{" else LATEX_SYMBOLS[name], stops), None
        if name in "%$#&_":
            return self.run(name), None
        if name == "|":
            return self.run("‖"), None
        if name == "}" or LATEX_SYMBOLS.get(name) in LATEX_CLOSERS.values():
            return self.run(LATEX_SYMBOLS.get(name, name), "p"), None
        if name in LATEX_SYMBOLS:
            return self.sign(LATEX_SYMBOLS[name]), None
        if name in LATEX_NARY:
            return LATEX_NARY[name], "nary"
        if name in LATEX_LIMITS:
            return self.run(name, "p"), "limit"
        if name in LATEX_FUNCTIONS:
            return self.run(name, "p") + ("" if self.peek() in ("^", "_", "(", "{", None) else self.run("\u2009")), None
        if name in ("bmod", "mod"):
            return self.run(" mod ", "p"), None
        if name == "pmod":
            return self.run("\u2003(mod ", "p") + self.group() + self.run(")", "p"), None
        if name in ("frac", "dfrac", "tfrac", "cfrac"):
            return f"<m:f><m:num>{self.group()}</m:num><m:den>{self.group()}</m:den></m:f>", None
        if name in ("binom", "dbinom", "tbinom", "atop"):
            return self.delimited("(", ")", '<m:f><m:fPr><m:type m:val="noBar"/></m:fPr>'
                                  f"<m:num>{self.group()}</m:num><m:den>{self.group()}</m:den></m:f>"), None
        if name == "sqrt":
            degree = ""
            if self.peek() == "[":
                self.take()
                degree = self.row(("]",))
                self.take("]")
            hidden = "" if degree else '<m:radPr><m:degHide m:val="1"/></m:radPr>'
            return f"<m:rad>{hidden}<m:deg>{degree}</m:deg><m:e>{self.group()}</m:e></m:rad>", None
        if name in ("overline", "bar", "underline"):
            place = "bot" if name == "underline" else "top"
            return f'<m:bar><m:barPr><m:pos m:val="{place}"/></m:barPr><m:e>{self.group()}</m:e></m:bar>', None
        if name in LATEX_ACCENTS:
            return (f'<m:acc><m:accPr><m:chr m:val="{LATEX_ACCENTS[name]}"/></m:accPr>'
                    f"<m:e>{self.group()}</m:e></m:acc>"), None
        if name in ("overbrace", "underbrace"):
            sign, place, against = ("⏞", "top", "bot") if name == "overbrace" else ("⏟", "bot", "top")
            return (f'<m:groupChr><m:groupChrPr><m:chr m:val="{sign}"/><m:pos m:val="{place}"/>'
                    f'<m:vertJc m:val="{against}"/></m:groupChrPr><m:e>{self.group()}</m:e></m:groupChr>'), "limit"
        if name in ("underset", "overset", "stackrel"):
            return self.stacked(name, stops)
        if name == "not":
            following = self.take()
            symbol = LATEX_SYMBOLS.get(following[1:]) if following.startswith("\\") else following
            if symbol is None:
                raise ValueError(following)
            return self.run(LATEX_NEGATED.get(symbol, symbol + "\u0338")), None
        if name == "left":
            opening, pieces = self.delimiter(), []
            while True:
                pieces.append(self.row(("\\right", "\\middle")))
                if self.take() == "\\right":
                    break
                pieces.append(self.run(self.delimiter()))
            return self.delimited(opening, self.delimiter(), "".join(pieces)), None
        if name == "begin":
            kind = self.raw_group()
            if kind not in LATEX_MATRICES:
                raise ValueError(kind)
            return self.matrix(kind), None
        if name in LATEX_FONTS or name in LATEX_ALPHABETS:
            return self.styled(name), "limit" if name == "operatorname*" else None
        if name in ("substack", "tag", "label", "phantom", "hspace", "vspace", "color"):
            inner = self.raw_group() if name != "substack" else self.group()
            return (inner if name == "substack" else self.run(f"\u2003({inner})") if name == "tag" else ""), None
        raise ValueError("\\" + name)

    def styled(self, name):
        start = self.place
        try:
            text = self.raw_group() if self.peek() == "{" else self.take()
        except ValueError:
            text = "\\"
        if "\\" in text:
            # Symbols inside: keep them, let go of the font.
            self.place = start
            return self.group()
        if text == "mod":
            return self.run(" mod ", "p")
        if name in LATEX_ALPHABETS:
            capitals, small = LATEX_ALPHABETS[name]
            text = "".join(capitals[ord(ch) - 65] if "A" <= ch <= "Z" else
                           small[ord(ch) - 97] if small and "a" <= ch <= "z" else ch for ch in text)
            return self.run(text, "p")
        return self.run(text, LATEX_FONTS[name]) if text else ""

    def stacked(self, name, stops):
        r"""\underset{i=1}{\overset{n}{\sum}} is the reader's way to write a sum."""
        extra = self.group()
        braced = self.peek() == "{"
        if braced:
            self.take()
        while self.peek() in ("\\displaystyle", "\\,", "\\!"):
            self.take()
        inner = ("",)
        if self.peek() is not None and self.peek() != "}":
            inner = (self.command(self.take()[1:], ("}",)) if self.peek().startswith("\\") else self.atom(("}",)))
        base, kind = inner if len(inner) == 2 else ("", None)
        if kind == "bounded":
            bounds, base = base
        else:
            bounds = ["", ""]
        rest = self.row(("}",)) if braced else ""
        if braced:
            self.take("}")
        bounds[name != "underset"] += extra
        if kind in ("nary", "bounded") and not rest:
            return self.finish_bounds(bounds, base, stops)
        if kind == "nary":
            base = self.run(base)
        tag = "limLow" if name == "underset" else "limUpp"
        return f"<m:{tag}><m:e>{base}{rest}</m:e><m:lim>{extra}</m:lim></m:{tag}>", "limit"

    def finish_bounds(self, bounds, base, stops):
        # Still inside another \underset: hand the bounds outwards.
        if stops == ("}",) and self.peek() == "}":
            return (bounds, base), "bounded"
        below, above = self.scripts()
        return self.with_scripts(base, "nary", bounds[0] + below, bounds[1] + above, stops), None


def formula_xml(latex, confidence, small=""):
    """The equation, or the bare LaTeX when it holds something Word cannot show."""
    doubtful = confidence < FORMULA_DOUBT
    try:
        return LatexToWord(latex, doubtful, small).convert()
    except (ValueError, IndexError):
        return (f'<w:r><w:rPr>{small}<w:highlight w:val="yellow"/></w:rPr>'
                f'<w:t xml:space="preserve">{xml_escape(latex)}</w:t></w:r>')


def plain_text(text, formulas):
    """The text with its formulas written out."""
    def written_out(mark):
        number = ord(mark.group()) - FORMULA_MARK
        equation = formula_xml(formulas[number][2], 1.0) if number < len(formulas) else ""
        return xml_unescape(re.sub("<[^>]*>", "", equation.replace("</m:num>", "/")))
    return FORMULA_MARKS.sub(written_out, text)


def plain_words(words, formulas):
    return [(plain_text(word[0], formulas), *word[1:]) for word in words] if formulas else words


def formula_html(latex):
    """The equation as MathML, which browsers draw by themselves."""
    try:
        equation = re.sub(r"<w:rPr>.*?</w:rPr>", "", LatexToWord(latex).convert())
        root = ElementTree.fromstring(re.sub(r"(</?|\s)m:", r"\1", equation))
    except (ValueError, IndexError, ElementTree.ParseError):
        return f"<code>{html.escape(latex)}</code>"

    def inside(node):
        return f"<mrow>{''.join(map(shown, node))}</mrow>" if node is not None else "<mrow></mrow>"

    def sign(text, stretchy=""):
        return f"<mo{stretchy}>{html.escape(text)}</mo>" if text else ""

    def shown(node):
        part = {child.tag: child for child in node}
        one = {name: inside(child) for name, child in part.items()}
        value = {child.tag: child.get("val") for name in part if name.endswith("Pr") for child in part[name]}
        base = one.get("e", "")
        if node.tag == "r":
            text = node.findtext("t") or ""
            if node.find("rPr/nor") is not None:
                return f"<mtext>{html.escape(text)}</mtext>"
            looks = {"b": "bold", "bi": "bold-italic", "i": "italic"}.get((node.find("rPr/sty").get("val") if node.find("rPr/sty") is not None else ""))
            looks = f' mathvariant="{looks}"' if looks else ""
            return "".join(f"<mn{looks}>{piece}</mn>" if piece[0].isdigit() else f"<mi{looks}>{html.escape(piece)}</mi>" if piece.isalpha()
                           else sign(piece) for piece in re.findall(r"\d+(?:[.,]\d+)?|\S", text))
        if node.tag == "f":
            flat = ' linethickness="0"' if value.get("type") == "noBar" else ""
            return f"<mfrac{flat}>{one['num']}{one['den']}</mfrac>"
        if node.tag in ("sSub", "sSup", "sSubSup"):
            scripts = one.get("sub", "") + one.get("sup", "")
            return f"<m{node.tag[1:].lower()}>{base}{scripts}</m{node.tag[1:].lower()}>"
        if node.tag == "nary":
            low, high = ("" if hide in part["naryPr"].attrib or part["naryPr"].find(hide) is not None else one[name]
                         for hide, name in (("subHide", "sub"), ("supHide", "sup")))
            tag = "under over" if value.get("limLoc") == "undOvr" else "sub sup"
            tag = "m" + "".join(name for name, there in zip(tag.split(), (low, high)) if there)
            big = sign(value.get("chr") or "∫")
            return (f"<{tag}>{big}{low}{high}</{tag}>" if low or high else big) + base
        if node.tag in ("limLow", "limUpp"):
            tag = "munder" if node.tag == "limLow" else "mover"
            return f"<{tag}>{base}{one['lim']}</{tag}>"
        if node.tag == "d":
            return f"<mrow>{sign(value.get('begChr', '('))}{base}{sign(value.get('endChr', ')'))}</mrow>"
        if node.tag == "m":
            rows = "".join(f"<mtr>{''.join(f'<mtd>{inside(cell)}</mtd>' for cell in row)}</mtr>" for row in node.findall("mr"))
            return f"<mtable>{rows}</mtable>"
        if node.tag == "rad":
            return f"<msqrt>{base}</msqrt>" if "degHide" in value or not len(part["deg"]) else f"<mroot>{base}{one['deg']}</mroot>"
        if node.tag == "bar":
            # Browsers draw a stretched bar too short.
            return f'<mrow class="{"under" if value.get("pos") == "bot" else "over"}">{base}</mrow>'
        if node.tag in ("acc", "groupChr"):
            below = value.get("pos") == "bot"
            mark = sign(value.get("chr"), ' stretchy="true"' if node.tag != "acc" else ' stretchy="false"')
            tag = "munder" if below else "mover"
            return f'<{tag} accent{"under" * below}="true">{base}{mark}</{tag}>'
        return inside(node) if not node.tag.endswith("Pr") else ""

    return f"<math>{inside(root)}</math>"
