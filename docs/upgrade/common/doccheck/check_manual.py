"""Checks the user manual: runs its examples and programs and compares their output.

利用者向けの文書(チュートリアル、ユーザーガイド、リファレンス、プログラム集)の例を、
実装のコマンドライン(cli-contract.md のファイルの実行)を通して走らせ、書いてある出力と
比べる。あわせて、検査を黙って外れる書き方、リファレンスの索引と必須識別子の一覧の食い違い、
文書の構成の欠け、壊れた相対リンクを見つける。Python の標準ライブラリだけで書き、実装の
言語に依存しない。記法と規則は README.md にある。
"""

import argparse
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_TIMEOUT = 10
DEFAULT_NAME = "sucheme"
PARTS = ["tutorial", "guide", "reference", "programs"]
KINDS = {"scheme", "output", "console", "text", "mermaid"}
FILE_KINDS = {"scheme", "text"}
PROGRAM_SIDECARS = (".out", ".err", ".args", ".in")
FILE_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*\Z")
EXIT_AT_END = re.compile(r"\[exit (\d+)\]\n?\Z")
REPORT_WIDTH = 300


def default_identifiers() -> Path:
    """Returns the identifier lists of the acceptance tests next to this directory in the kit."""
    return Path(__file__).resolve().parent.parent / "acceptance" / "identifiers"


# ---------------------------------------------------------------- 実行

@dataclass
class Run:
    stdout: str
    stderr: str
    exit: int | None
    timed_out: bool = False
    error: str = ""


def _env(extra_path=None):
    env = {**os.environ, "LC_ALL": "C.UTF-8"}
    if extra_path:
        env["PATH"] = f"{extra_path}{os.pathsep}{env.get('PATH', '')}"
    return env


def execute(argv, cwd, timeout, stdin=b"", merge=False, path=None) -> Run:
    """Runs argv in cwd with its own process group and returns what it wrote.

    制限時間を過ぎたら、プロセスグループごと止める。merge が真なら、標準エラーを標準出力に
    まとめる(console のブロックは、端末に見える順のまま比べるため)。
    """
    try:
        proc = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT if merge else subprocess.PIPE,
                                start_new_session=True, env=_env(path))
    except OSError as e:
        return Run("", "", None, error=str(e))
    timed_out = False
    try:
        out, err = proc.communicate(stdin, timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        _kill(proc)
        out, err = proc.communicate()
    # Why: プログラムが残した子孫のプロセスは、終わった後もプロセスグループごと止める。
    _kill(proc)
    return Run(_decode(out), _decode(err), proc.returncode, timed_out)


def _decode(data):
    return (data or b"").decode("utf-8", errors="replace")


def _kill(proc):
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def resolve_command(argv):
    """Makes the relative paths in the command absolute, since programs run in other directories.

    直すのは、`-` で始まらず絶対でない語のうち、`/` を含むか `.` か `..` で存在するものと、存在する
    ふつうのファイルの名前である。`/` を含まないフォルダの名前(`python3 -m sucheme` の `sucheme`)は
    パスと読まない(パスとして渡すフォルダは `./lib` のように書く)。
    先頭の語がパスでなく、PATH から探すコマンドの名前なら、ここで探して絶対パスにする。
    console のブロックの包み(--name の名前)が PATH の先頭に入るので、同じ名前のまま渡すと、
    包みが自分自身を呼び続ける。
    """
    resolved = []
    for index, token in enumerate(argv):
        p = Path(token)
        if not token.startswith("-") and not p.is_absolute() and (
                p.is_file() or (("/" in token or token in (".", "..")) and p.exists())):
            token = str(p.resolve())
        elif index == 0 and "/" not in token:
            token = shutil.which(token) or token
        resolved.append(token)
    return resolved


# ---------------------------------------------------------------- Markdown の読み取り

@dataclass
class Block:
    kind: str
    attrs: list
    lines: list
    line: int  # 開きのフェンスの行(1から)
    fresh: bool = False
    file: str | None = None
    output: "Block | None" = None


@dataclass
class Page:
    path: Path
    rel: str
    blocks: list = field(default_factory=list)
    links: list = field(default_factory=list)  # (行, リンク先の文字列)
    problems: list = field(default_factory=list)
    lists: list = field(default_factory=list)  # 開いているリストの項目の、中身の桁(外側から)
    in_html: bool = False  # HTML のブロックの中か(空行まで)
    quote_html: bool = False  # 前の行が、引用の中で始まった HTML のブロックの行か(その入れ物が続くあいだ)
    # 前の引用の行で開いていた、引用の中の入れ物(None は引用、数は引用の中の項目の中身の桁)。引用の段落の
    # 遅延継続の行のあいだも残す。項目の印の行や、項目を閉じる行では使わない
    quote_path: list = field(default_factory=list)
    # 引用の中で見出しの下線と言い切らなかった行(para_unsure)の後、段落が続くあいだか。後の引用の行は、
    # どれも段落と同じ入れ物の行でありうると読む
    quote_loose: bool = False
    # HTML のブロックを中身で始めた項目の、中身の桁(項目の印の行で、GitHub の描画系の一覧の名前のタグか、
    # タグだけの中身で始まったときだけ。ほかは 0 で、空行まで続くと読む)
    html_base: int = 0
    prev_plain: bool = False  # 前の行が、項目の印の行でも引用の行でもなく、引用で始まった段落でもない段落の文か
    para_quoted: bool = False  # いまの段落が引用の行(項目の中身の引用を含む)で始まったか
    piped: bool = False  # 前の空行の後に `|` を含む行があったか(表の中でありうる)
    comment_in_html: bool = False  # 開いている注釈が HTML のブロックの中で始まったか
    in_paragraph: bool = False  # 前の行が段落の文でありうるか(項目の印の行の文も含む。遅延継続に使う)
    # 前の行が `=` か `-` だけの行か(下線と読まなかったものは、表示では見出しの下線でありうる)。下線と読んだ
    # ものと、空行や注釈の後のものは、in_paragraph が偽になるので使われない
    prev_underline: bool = False
    para_ref: bool = False  # いまの段落が、リンクの参照か脚注の定義の形(`[r]:`)で始まったか
    # いまの引用の中の段落で、見出しの下線でありうる行を段落の文と読んだか(段落が定義だけなら下線にならない)。
    # 段落が続くあいだ、後の行も見出しの下線の後でありうると読む(断る側)
    para_unsure: bool = False
    # 遅延継続の行で、表示では開いたままでありうる項目の中身の桁。注釈が項目の中で閉じるかと、遅延継続かの
    # 判定に使う(字下げの判定は、閉じたと読む lists で数える。どちらも断る側に倒れる)
    held: list | None = None
    in_comment: bool = False  # HTML の注釈の中か
    comment_base: int = 0  # 開いている注釈のブロックを含む項目の、中身の桁

    def problem(self, line, text):
        self.problems.append(f"{self.rel}:{line}: {text}")


OPEN_FENCE = re.compile(r"(`{3,})(.*)\Z")
INDENTED_FENCE = re.compile(r" {1,3}(`{3,}|~{3,})")
TILDE_FENCE = re.compile(r"\s*~{3,}")
QUOTED_FENCE = re.compile(r"\s*(?:>\s*)+(`{3,}|~{3,})")
LISTED_FENCE = re.compile(r"\s*(?:[-*+]|\d+[.)])\s+(`{3,}|~{3,})")
LIST_ITEM = re.compile(r"( *)([-*+]|\d{1,9}[.)])( +|\Z)")
QUOTE_MARK = re.compile(r" {0,3}> ?")
SETEXT_UNDERLINE = re.compile(r"(?:=+|-+)[ \t]*\Z")
# 空行で終わる HTML のブロックの始まり(CommonMark の種類6と7)。種類6はブロックの要素の名前で始まる行、
# 種類7は、どの名前でも、完全な開きタグか閉じタグだけの行である。オートリンクや、文が続くインラインの
# HTML はブロックを始めない。
# 名前の一覧は GitHub の描画系(cmark-gfm)のもので、0.29 の一覧にある source を含み、0.31 で加わった
# search を含まない。
HTML_BLOCK_NAMES = (
    "address|article|aside|base|basefont|blockquote|body|caption|center|col|colgroup|dd|details|dialog|dir|div|dl|dt"
    "|fieldset|figcaption|figure|footer|form|frame|frameset|h[1-6]|head|header|hr|html|iframe|legend|li|link|main"
    "|menu|menuitem|nav|noframes|ol|optgroup|option|p|param|section|source|summary|table|tbody|td|tfoot|th|thead"
    "|title|tr|track|ul")
# タグの中の空白には、空白とタブのほかに \v と \f も入る。タグだけの行の、タグの後ろの空白には、
# 空白とタブと \f が入り、\v は入らない(どちらも GitHub の描画系で確かめた)。
TAG_SPACE = r"[ \t\v\f]"
HTML_ATTRIBUTE = (rf"""(?:{TAG_SPACE}+[A-Za-z_:][A-Za-z0-9_.:-]*"""
                  rf"""(?:{TAG_SPACE}*={TAG_SPACE}*(?:[^ \t\v\f"'=<>`]+|'[^']*'|"[^"]*"))?)""")
# 段落を閉じる種類6の行。段落に割り込めるかを決めるので、GitHub の一覧から外れてはならない。
HTML_BLOCK_START = re.compile(rf"</?(?:{HTML_BLOCK_NAMES})(?:{TAG_SPACE}|>|/>|\Z)", re.IGNORECASE)
# 種類7: どの名前でも、完全な開きタグか閉じタグだけの行。段落と同じ入れ物の中では段落に割り込めない。
HTML_TAG_LINE = re.compile(
    rf"(?:<[A-Za-z][A-Za-z0-9-]*{HTML_ATTRIBUTE}*{TAG_SPACE}*/?>|</[A-Za-z][A-Za-z0-9-]*{TAG_SPACE}*>)[ \t\f]*\Z")
# 新しいブロックの始まりの行が HTML のブロックかを見る(種類6か種類7)。種類6には 0.31 の search も
# 入れる(GitHub では段落になるが、HTML のブロックと多めに読めば断る側に倒れる)。
HTML_START = re.compile(
    rf"</?(?:{HTML_BLOCK_NAMES}|search)(?:{TAG_SPACE}|>|/>|\Z)|{HTML_TAG_LINE.pattern}", re.IGNORECASE)
# 空行では終わらず、閉じの印まで続く HTML のブロック(CommonMark の種類1、3、4、5)。<pre> は別に断る。
HTML_TO_END = re.compile(rf"<(?:(?:script|style|textarea)(?:{TAG_SPACE}|>|\Z)|\?|![A-Za-z]|!\[CDATA\[)",
                         re.IGNORECASE)
# `|` の無い1列の表の区切りの行(`:` の無い `-` だけの行は setext の下線か区切り線なので、`:` があるものだけ)。
TABLE_DELIMITER = re.compile(r":-+:?|-+:")
# 前か後ろに \f か \v が付いた `-` だけの行。見出しの下線にも区切り線にもならず、1列の表の区切りの行になる。
SPACED_TABLE_DELIMITER = re.compile(r"[ \t\f\v]*[\f\v][ \t\f\v]*-+[ \t\f\v]*|-+[ \t]*[\f\v][ \t\f\v]*")
ATX_HEADING = re.compile(r" {0,3}#{1,6}(?:[ \t]|\Z)")
THEMATIC_BREAK = re.compile(r" {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*\Z")
HTML_CODE = re.compile(r"<(pre|code)\b", re.IGNORECASE)
INLINE_CODE = re.compile(r"`+[^`]*`+")
# リンクの参照か脚注の定義の始まり。定義だけの段落の後の `=` か `-` だけの行は、見出しの下線にならない。
# ラベルは次の行に続けられるので、行の中でラベルが閉じない `[` で始まる行も、定義の始まりでありうると読む。
REFERENCE_DEFINITION = re.compile(r"\[(?:[^\]\\]|\\.)+\]:|\[(?:[^\]\\]|\\.)*\\?\Z")
LINK = re.compile(r"\[[^\]]*\]\((?:<([^>\n]*)>|([^)\s]+))[^)]*\)")


def parse_page(path: Path, rel: str) -> Page:
    """Reads the fenced blocks and links of a page and the ways of writing that escape the checks."""
    page = Page(path, rel)
    lines = path.read_text(encoding="utf-8").split("\n")
    i, last_end, last = 0, 0, None
    while i < len(lines):
        line = lines[i]
        if page.in_comment and not _blank(line) and _width(line.expandtabs(4)) < page.comment_base:
            # Why: 項目の中身の桁に届かない行で、項目と HTML のブロックが終わる。閉じない `<!--` が
            # 生の HTML として残り、後ろの表示が描画系で分かれるので、断ったうえで、後ろを検査する。
            page.problem(i + 1, "an HTML comment in a list item must close inside the item "
                                "(a less indented line ends the item and the comment)")
            page.in_comment = False
        m = None if page.in_comment else OPEN_FENCE.match(line)
        if m:
            fence = m.group(1)
            # Why: CommonMark では、3つまでの空白で字下げした行も閉じのフェンスになる。
            # 閉じと見なさないと、表示では外に出る行を、検査はブロックの中身と読んでしまう。
            close = re.compile(rf"( {{0,3}})`{{{len(fence)},}}\s*\Z")
            j = next((k for k in range(i + 1, len(lines)) if close.match(lines[k])), None)
            if j is None:
                page.problem(i + 1, "the fence is not closed")
                break
            if close.match(lines[j]).group(1):
                page.problem(j + 1, "an indented closing fence is not checked (write it at the start of the line)")
            if page.in_html:
                page.problem(i + 1, "a fence right after a line of an HTML block is shown as text, "
                                    "not as a code block (put a blank line before it)")
            page.lists.clear()
            page.held = None
            page.quote_html, page.quote_path = False, []
            # HTML のブロックの中のフェンスは生の HTML で、ブロックは空行まで続く(in_html は残す)。
            page.in_paragraph = False
            block = _block(page, m.group(2), lines[i + 1:j], i + 1)
            if block:
                between_blank = all(_blank(s) for s in lines[last_end:i])
                if block.kind == "output":
                    if (last and last.kind == "scheme" and last.file is None and last.output is None
                            and between_blank):
                        last.output = block
                    else:
                        page.problem(i + 1, "an output block must directly follow a scheme block "
                                            "(only blank lines between, one output for each)")
                else:
                    page.blocks.append(block)
            last = block
            last_end = j + 1
            i = j + 1
            continue
        _outside(page, i + 1, line)
        i += 1
    return page


def _blank(line):
    """Tells whether the line is blank in CommonMark (only spaces and tabs).

    \f や \v だけの行は空行ではなく、表の行や段落の文になる(GitHub の描画系で確かめた)。\r\n の改行は、
    ページを読むときに \n にそろう。
    """
    return not line.strip(" \t")


class _Shaky(int):
    """A content column of a list item that the display may not have open.

    HTML のブロックの中の `- a`(生の HTML)の桁と、HTML のブロックの行か見出しの下線でありうる行の後の行、前の
    空行の後に表の行がありうる行、段落に割り込む HTML のブロックの開きの行を遅延継続と読むときに、その行が
    閉じる項目の桁である。
    held の中で普通の桁と同じに比べられるが、段落の文の直後の 1 以外の番号の行がこの項目を閉じるときは、
    その行を項目と読まずに断る(表示では段落の続きでありうる)。
    """


def _block(page, info, lines, lineno):
    tokens = info.split()
    if not tokens:
        page.problem(lineno, "a fence without an info string is not checked (use text for plain text)")
        return None
    kind = tokens[0]
    if kind not in KINDS:
        page.problem(lineno, f"unknown info string {kind!r} (use one of {', '.join(sorted(KINDS))})")
        return None
    block = Block(kind, tokens[1:], lines, lineno)
    for tok in tokens[1:]:
        if tok == "fresh" and kind == "scheme" and block.file is None:
            block.fresh = True
        elif (tok.startswith("file=") and kind in FILE_KINDS and not block.fresh and block.file is None
              and FILE_NAME.match(tok[5:])):
            block.file = tok[5:]
        else:
            page.problem(lineno, f"the attribute {tok!r} is not allowed on {kind}")
    return block


# `<!-->` と `<!--->` は、それだけで注釈になる(CommonMark 0.31)。
INLINE_COMMENT = re.compile(r"<!--(?:-?>|.*?-->)")
# 行の中では、先に始まるほうが勝つ(インラインのコードの中の `<!--`、注釈の中のバッククォート)。
INLINE_HIDDEN = re.compile(INLINE_CODE.pattern + "|" + INLINE_COMMENT.pattern)
HTML_BLOCK_TO_END = ("a <script>, <style>, <textarea>, <?, <!X or <![CDATA[ HTML block is not checked "
                     "(it runs past blank lines to its own end)")
# Why: 段落の入れ物(引用、表、項目の印の行の中身)を細かく追うと見逃しが残るので、段落の行の直後の
# 1 以外の番号の行は、項目か段落の続きかによらず断る。
NUMBERED_AFTER_PARAGRAPH = ("a line numbered other than 1 right after a paragraph line may or may not start "
                            "a list item (put a blank line before it)")
# Why: 引用の中で見出しの下線と言い切らなかった行の後は、段落がどの入れ物で開いているかの読みが重なって
# 2つに収まらず、引用の中のタグだけの行は、読みによって段落の続きにも HTML のブロックの初めにもなる。どちらと
# 読んでも見逃しが残る(段落の続きと読めば項目を開いたままと読み、HTML のブロックと読めば後の行を遅延継続と
# 読まない)ので、段落が続くあいだの引用の中のタグだけの行は断る。
TAG_AFTER_UNDERLINE = ("a tag-only line in a quote after a possible heading underline may or may not start "
                       "an HTML block (put a blank line before it)")
EMPTY_ITEM = "an empty list item is not checked (write the item's text on the same line as its marker)"
INDENTED_CODE = ("an indented line can become an indented code block, which is not checked "
                 "(indent a nested list item by the width of its parent's marker)")


def _hide_comments(page, line):
    """Returns (the shown text of the line, whether the line belongs to an HTML comment block).

    CommonMark の規則に合わせる。行頭の `<!--`(開いているリストの項目の中身の桁から、空白3つまで)は
    HTML のブロックを始め、`-->` を含む行の終わりまでを隠す。HTML のブロックの中では、インラインの
    コードを読まない。ブロックの字下げが項目の中身の桁に届かなければ、そのリストを閉じる。
    閉じる行の `-->` の後ろは、Markdown として読まれない生の HTML なので、それを返す。
    行の途中の注釈は、同じ行で閉じるものだけを隠す。
    """
    if page.in_comment:
        end = line.find("-->")
        page.in_comment = end < 0
        return ("" if end < 0 else INLINE_COMMENT.sub("", line[end + 3:])), True
    expanded = line.expandtabs(4)
    width = _width(expanded)
    stack = page.lists
    if expanded.startswith("<!--", width) and width < _base_after_pop(stack, width, pop=False) + 4:
        page.comment_base = _base_after_pop(stack, width)
        # 行頭の注釈は、続いている HTML のブロックを終えない(in_html は残す)。ただし、項目の中身で始まった
        # HTML のブロックは、中身の桁に届かない行で項目とともに終わり、注釈は新しいブロックを始める。
        if page.in_html and width < page.html_base:
            page.in_html = False
        page.comment_in_html = page.in_html
        if page.held is not None:
            page.comment_base = max(page.comment_base, _base_after_pop(page.held, width))
        page.in_paragraph = False
        # Why: `<!-->` を同じ行で閉じると読むかは実装で分かれる。閉じると読み、後ろを検査する側に倒す。
        end = expanded.find("-->", width + 2)
        page.in_comment = end < 0
        return ("" if end < 0 else INLINE_COMMENT.sub("", expanded[end + 3:])), True
    return INLINE_HIDDEN.sub("", line), False


def _base_after_pop(stack, width, pop=True):
    """Returns the content column of the innermost list item that a line at the width stays in.

    pop が真なら、その行で閉じる項目を stack から除く。
    """
    k = len(stack)
    while k and width < stack[k - 1]:
        k -= 1
    if pop:
        del stack[k:]
    return stack[k - 1] if k else 0


def _outside(page, lineno, line):
    if page.in_comment and page.comment_in_html and _blank(line):
        # Why: HTML のブロックの中の `<!--` は生の HTML で、ブロックは空行で終わる。後ろの行は Markdown として
        # 描画されるが、生の `<!--` がそれを隠すかは描画系で分かれるので、断る(後ろは注釈の中として読む)。
        page.problem(lineno, "an HTML comment that starts inside an HTML block must close before a blank line")
        page.comment_in_html = False
    # Why: HTML の注釈の中は表示されない。注釈の中のリンクを、ページに届く道として数えない。
    text, hidden = _hide_comments(page, line)
    if hidden:
        # 行頭の注釈の行は、引用の外の行なので、引用の中の入れ物を閉じる。
        page.quote_html, page.quote_path = False, []
        # 注釈の後ろの生の HTML は、リンクにならないが、コードの要素は表示される。
        for m in HTML_CODE.finditer(text):
            page.problem(lineno, f"<{m.group(1).lower()}> is not checked (use a fenced block)")
        if "<!--" in text:
            page.problem(lineno, "an HTML comment after the end of a comment block must close on the same line")
        return
    if "<!--" in text:
        page.problem(lineno, "an HTML comment inside a line must close on the same line "
                             "(otherwise it is shown as text and the checker cannot tell what is hidden)")
    starts = _container_starts_comment(line.expandtabs(4), page.in_paragraph)
    if INDENTED_FENCE.match(line):
        page.problem(lineno, "an indented fence is not checked")
    elif TILDE_FENCE.match(line):
        page.problem(lineno, "a ~~~ fence is not checked (use ```)")
    elif QUOTED_FENCE.match(line):
        page.problem(lineno, "a fence in a quote is not checked")
    elif LISTED_FENCE.match(line):
        page.problem(lineno, "a fence in a list is not checked")
    else:
        message = _layout_problem(page, line)
        # 中身が注釈の行は、下でもっと詳しい問題を出すので、段落の直後の番号の行の問題を重ねない。
        if message and not (message is NUMBERED_AFTER_PARAGRAPH and starts is AMBIGUOUS):
            page.problem(lineno, message)
    for m in HTML_CODE.finditer(text):
        page.problem(lineno, f"<{m.group(1).lower()}> is not checked (use a fenced block)")
    if starts is HIDDEN:
        # 項目や引用の中身の注釈は HTML のブロックを始め、行の残りも生の HTML なので、リンクにならない
        # (字下げが深ければコードブロックで、これもリンクにならない)。
        # 段落でもないので、次の行は段落の続きにならない。
        page.in_paragraph = False
        return
    if starts is AMBIGUOUS:
        # Why: 項目か段落の続きかを検査は近似でしか追えず、どちらに読んでも後ろの見逃しが残るので、問題にする。
        # リンクは数える(多めに数える側)。
        page.problem(lineno, AMBIGUOUS_COMMENT_ITEM)
    for m in LINK.finditer(text):
        page.links.append((lineno, m.group(1) if m.group(1) is not None else m.group(2)))


HIDDEN = "hidden"
AMBIGUOUS = "ambiguous"
AMBIGUOUS_COMMENT_ITEM = ("a line numbered other than 1 whose content (after any nested list or quote markers) starts "
                          "with an HTML comment, right after a paragraph line, may be a list item or part of the paragraph "
                          "(put a blank line before it, or move the comment)")


def _container_starts_comment(expanded, after_paragraph):
    """Tells whether the line, after its list item and quote markers, starts with an HTML comment.

    項目や引用の中身の `<!--` は、行頭の注釈と同じく HTML のブロックを始める。中身の桁から4つ以上の字下げならインデント
    されたコードブロックで、これもリンクにも段落にもならないので、区別しない。after_paragraph は、前の行で段落が開いて
    いたか。行頭の注釈のブロックは、この前に _hide_comments が読む。
    HIDDEN(行の残りを隠す)、AMBIGUOUS(項目か段落の続きか分からない)、False のどれかを返す。
    """
    text, after_quote, result = expanded, False, HIDDEN
    while mark := _list_item(text, False) or QUOTE_MARK.match(text):
        is_item = mark.re is LIST_ITEM
        if is_item and _numbered_not_one(mark):
            # 1 以外の番号の行は段落に割り込めず、段落の続きになる。段落が閉じたか(項目の外か)を検査は近似で
            # しか追えないので、段落の後の行の初めでは、分からないと返す(呼ぶ側が問題にする)。項目の中身の初めでは段落が
            # 無いので項目である。引用の中の段落は追わないので、引用の中では段落の続きでありうると読み、リンクを
            # 数える(次のタグだけの行は、引用の段落の後として HTML のブロックを始めると読む)。
            if after_quote:
                return False
            if text is expanded and after_paragraph:
                result = AMBIGUOUS
        after_quote = not is_item
        text = text[mark.end():]
    return result if text.lstrip(" ").startswith("<!--") else False


def _width(expanded):
    return len(expanded) - len(expanded.lstrip(" "))


def _list_item(expanded, interrupts):
    """Returns the match of a list item at the start of the expanded line, or None.

    区切り線(`- - -`、`* * *`)は項目ではない。1 以外で始まる番号の項目は段落に割り込めないので、
    同じ入れ物の段落の文に続く行(interrupts)では項目と読まない。
    """
    item = LIST_ITEM.match(expanded)
    if not item or THEMATIC_BREAK.match(expanded):
        return None
    if interrupts and _numbered_not_one(item):
        return None
    return item


def _innermost_content(content):
    """Returns the content of the innermost list item opened on the same line (`- - a` gives `a`), or None.

    入れ子の項目の印の後ろに5つ以上の空白があれば、その中身はインデントされたコードブロックなので None を返す。
    入れ子の項目が空(`- -`)なら、空の文字列を返す。
    """
    item = _list_item(content, False)
    while item:
        if not content[item.end():].strip():
            return ""
        if len(item.group(3)) > 4:
            return None
        content = content[item.end():]
        item = _list_item(content, False)
    return content


def _strip_quotes(text):
    quote = QUOTE_MARK.match(text)
    while quote:
        text = text[quote.end():]
        quote = QUOTE_MARK.match(text)
    return text


def _quote_path(text, open_path, interrupts):
    """Returns (the containers of a quote line, how many open ones continue, the text in all, the text in those).

    text は引用の印で始まる行の中身(外側の項目の印の後ろ)である。open_path は前の引用の行で開いていた
    入れ物(None は引用、数は引用の中の項目の中身の桁)で、続く入れ物を順に確かめた後、新しい引用と項目を
    足す(CommonMark の入れ物の照合)。項目は、空白だけの行では続き、中身の桁に届く字下げで続く。
    interrupts が真(前の行が引用の中の段落)で、開いていた入れ物がすべて続くときは、1 以外の番号の項目と
    空の項目は段落に割り込めないので、新しい項目と読まない。中身の桁の後ろの空白は外す(4つ以上なら
    インデントされたコードブロックで、_quoted_code が引用の中の字下げとして断る。印の後ろに5つ以上の空白が
    ある項目も同じなので、中身の桁は印の後ろの空白までとする)。最後の値は、続いた入れ物の中の文(新しい
    入れ物の印を外す前)で、HTML のブロックの続きの行が空かを見るのに使う(ブロックの中では新しい入れ物を
    開かない)。
    """
    path = []
    for step in open_path:
        if step is None:
            quote = QUOTE_MARK.match(text)
            if not quote:
                break
            text = text[quote.end():]
        elif _blank(text) or _width(text) >= step:
            text = text[step:]
        else:
            break
        path.append(step)
    matched, kept = len(path), text
    while True:
        quote = QUOTE_MARK.match(text)
        if quote:
            path.append(None)
            text = text[quote.end():]
            continue
        interrupting = interrupts and len(path) == matched == len(open_path)
        item = _list_item(text, interrupting)
        empty = bool(item) and _blank(text[item.end():])
        # 空の項目の中身の桁は、印の後ろの1桁である。
        if not item or (empty and interrupting):
            break
        path.append(item.start(3) + 1 if empty else item.end())
        text = text[item.end():]
    return path, matched, text.lstrip(" "), kept


def _quoted_code(text):
    """Returns whether the text after quote markers opens an indented code block.

    引用の印の後ろから数えて4桁以上の字下げと、引用の中の項目(同じ行で入れ子にした項目と、その中の
    引用を含む)の印の後ろの5つ以上の空白を見る。
    """
    text = _strip_quotes(text)
    if _width(text) >= 4:
        return True
    item = _list_item(text, False)
    if not item:
        return False
    if len(item.group(3)) > 4:
        return True
    content = _innermost_content(text[item.end():])
    return content is None or (content.startswith(">") and _quoted_code(content))


def _numbered_not_one(item):
    return item.group(2)[0].isdigit() and int(item.group(2)[:-1]) != 1


def _layout_problem(page, line):
    """Returns why the line may escape the checks as an indented code block, following the open list items.

    字下げは、タブを元の行の4桁ごとの位置まで進めて数える。リストの項目の中では、項目の中身の桁から
    4つ以上の字下げがインデントされたコードブロックになる。項目の印の後ろに5つ以上の空白があれば、
    項目の中身がインデントされたコードブロックになる。引用は、どの字下げの位置でも、引用の印の
    後ろから数え、引用の中のリストの入れ子は追わない。
    字下げの足りない行は、段落の続き(遅延継続)でも項目を閉じたと読む(後の行を外側から数えて断る)。
    表示では閉じない項目は、page.held に残して、注釈の閉じの判定に使う。
    CommonMark を細かく真似ると見逃しが残りやすい形(空の項目、字下げした区切り線)は、断る。
    """
    if _blank(line):
        page.in_paragraph = page.in_html = page.piped = page.quote_html = False
        page.quote_path = []
        return None
    expanded = line.expandtabs(4)
    width = _width(expanded)
    if page.in_html and width < page.html_base:
        # Why: 項目の中身で始まった HTML のブロックは、その項目の中身の桁に届かない行で、項目とともに終わる
        # (HTML のブロックに遅延継続は無い)。その行は段落の続きでもない。
        page.in_html = page.in_paragraph = False
    stack = page.lists
    rest = expanded[width:]
    in_paragraph = page.in_paragraph
    was_quoted = page.para_quoted
    # 表の行の後は段落でない。表は `|` の無い行も空行まで行として取り込むので、表かは見分けず、前の空行の
    # 後に `|` を含む行があれば段落でないと読む(タグだけの行で HTML のブロックを始めると読み、断る側に倒れる)。
    after_pipe = page.piped
    after_underline = page.prev_underline
    page.piped = bool(after_pipe or "|" in line or TABLE_DELIMITER.fullmatch(rest.strip())
                      or SPACED_TABLE_DELIMITER.fullmatch(rest))
    # Why: 段落の文の直後の、ブロックを始めない行は段落の続き(遅延継続)で、表示では項目を閉じない。
    # 字下げは閉じたと読む lists で数え(後の行の字下げを外側から数えて断る)、開いたままの項目は
    # held に残して、その後に開いた注釈が項目の外で終わるのを断るのに使う。遅延継続は、表示で
    # 開いている項目(held)を基準に判定する。遅延継続と読みすぎても、held が深く残って断る側に
    # 倒れるだけなので、段落に割り込める HTML のブロックの開きは除かない。
    shown = page.held if page.held is not None else stack
    closes = bool(shown) and width < shown[-1]
    # Why: 閉じると読んだ項目が、表示では開いていないかもしれない項目(_Shaky)なら、段落の後の 1 以外の番号の
    # 行は、表示では段落の続きでありうる。項目と読んで積むと後ろの字下げを深い基準で数えるので、断る。
    shaky = in_paragraph and closes and page.held is not None and isinstance(shown[-1], _Shaky)
    # 見出し、区切り線、setext の下線は段落ではない(後の行は段落の続きにならない)。setext の下線は、
    # 段落と同じ入れ物の中(項目を閉じない)のときだけである。中身の桁から4つ以上の字下げは、下で
    # インデントされたコードブロックとして断るので、ここでは数えない。
    # Why: 項目の印の行や引用の行の中身が段落かを細かく追うと見逃しが残るので、引用の外の行は、前の行が項目の
    # 印の行でも引用の行でもない段落の文のときだけ下線と読む(下線と読まなければ段落の文と読み、断る側に
    # 倒れる)。引用の中の行は、下の引用の分岐で、段落と同じ入れ物かを追って読む。定義の形で始まる段落の後の
    # 行と、見出しの下線でありうる行の後の行(前の行が見出しなら、新しい段落の初めの行である)は、下線と読まずに
    # 段落の文と読む(prev_underline で、次の行を見出しの下線でありうる行の後と読む)。
    setext = bool(in_paragraph and page.prev_plain and not closes and SETEXT_UNDERLINE.match(rest)
                  and not page.para_ref and not after_underline)
    page.prev_underline = bool(SETEXT_UNDERLINE.match(rest))
    # Why: 下線の形の行は区切り線より先に下線として見られ、定義だけの段落の後では段落の文になるので、定義の形で
    # 始まる段落と同じ入れ物の `---` も区切り線と読まない(引用で始まった段落の後の行は遅延継続になれず、引用の
    # 中の行は下の引用の分岐で読む)。閉じる項目が開いていないことがある項目のときと、引用の段落の下線と
    # 言い切らなかった行(para_unsure)の後は、段落が項目や引用の外で始まっていることがあるので、同じく読む。
    ref_under = bool(in_paragraph and (not closes or shaky) and (not was_quoted or page.para_unsure)
                     and page.para_ref and SETEXT_UNDERLINE.match(rest))
    heading = bool(ATX_HEADING.match(rest) or (THEMATIC_BREAK.match(rest) and not ref_under) or setext)
    page.in_paragraph = not heading
    # 引用で始まった段落は、`>` の無い続きの行(遅延継続)の後も引用の中の段落で、下線は遅延継続になれない。
    marker = _list_item(expanded, False)
    inner = _innermost_content(expanded[marker.end():]) if marker else rest
    quoted = (inner or "").startswith(">")
    after_quote_html, page.quote_html = page.quote_html, False
    # 項目の印の行と、項目を閉じる行の引用は、前の引用の中の入れ物を続けない(新しい引用である)。
    # Why: 閉じる項目が表示では開いていないことがある項目なら、その行は前の引用の段落の続きでありうるので、
    # 入れ物を続けると読む(段落の続きと読めば、後の行を遅延継続と読み、断る側に倒れる)。
    old_path, page.quote_path = page.quote_path, []
    open_path = [] if marker or (closes and not shaky) else old_path
    # 引用の中で下線と言い切らなかった行の後の、同じ段落の行か(項目の印の行と、項目を閉じる行は新しい引用である)。
    loose = page.quote_loose and bool(open_path)
    quote_line, lazy_quote, unsure, tag_unsure = quoted, False, False, False
    if quoted:
        # 空の引用の行と、引用の中の見出し、区切り線、HTML のブロックの行は、段落を開かない(後の行は
        # 段落の続きでない)。タグだけの行(種類7)は段落に割り込めないので、同じ入れ物の中の段落の途中
        # (引用で始まった段落の入れ物がすべて続き、新しい入れ物を開かない行)なら段落の続きで、それ以外は
        # 新しい入れ物の中の HTML のブロックである。
        # Why: 引用の外の行は、引用の段落の遅延継続で、見出しの下線にならない(下線でありうると読むと、次の
        # タグだけの行を HTML のブロックと読み、遅延継続を見落とす)。
        # 引用の中の入れ物(open_path)が残るのは、引用で始まった段落の行の後だけである。
        after_quoted_paragraph = in_paragraph
        text = inner
        path, matched, inner, kept = _quote_path(text, open_path, after_quoted_paragraph)
        continued = bool(open_path) and matched == len(open_path)
        # 引用で始まった段落と同じ入れ物の中の行か(入れ物がすべて続き、新しい入れ物を開かない)。
        in_quoted_paragraph = after_quoted_paragraph and continued and len(path) == matched
        # 段落に割り込む HTML のブロックの開きの行は、どの読みでも HTML のブロックを始める。
        tag_unsure = loose and bool(HTML_TAG_LINE.match(inner)) and not HTML_BLOCK_START.match(inner)
        # Why: 引用の中で始まった HTML のブロックは、その入れ物(引用と、引用の中の項目)がすべて続く行で
        # だけ続き、その行は段落ではない(後の行は遅延継続にならない)。HTML のブロックの中では、新しい
        # 入れ物を開かない。
        html_continues = after_quote_html and continued
        page.quote_html = not _blank(kept) and bool(
            html_continues or HTML_BLOCK_START.match(inner)
            or (HTML_TAG_LINE.match(inner) and not in_quoted_paragraph))
        # 引用の中の段落と同じ入れ物の `=` か `-` だけの行は見出しの下線で、段落を閉じる(段落の初めの行と
        # 遅延継続の行は下線にならない)。定義の形で始まる段落の後では、引用の外と同じく段落の文と読む。
        # Why: 引用の中では、次のタグだけの行も段落の続きと読むので、段落の残りの行を見出しの下線でありうる
        # 行の後と読み(para_unsure)、後の遅延継続が閉じる項目を、開いていないことがある項目にする。
        # Why: 開いていないことがある項目を閉じる行で入れ物を続けたときは、その行は新しい引用の初めの行でも
        # ありうるので、下線と言い切らず、定義の形の段落の後と同じく段落の文と読む(`---` は、どちらの読みでも
        # 段落を閉じる)。
        quote_under = bool(in_quoted_paragraph and SETEXT_UNDERLINE.match(inner))
        unsure = quote_under and (page.para_ref or (closes and bool(open_path)))
        quoted = not _blank(inner) and not (
            ATX_HEADING.match(inner) or (THEMATIC_BREAK.match(inner) and not (quote_under and page.para_ref))
            or page.quote_html or (quote_under and not unsure))
        page.in_paragraph = quoted
        # Why: 引用の段落の入れ物の一部だけが続き、新しい入れ物を開かない段落の文の行は、段落の続き(引用の中の
        # 遅延継続)で、段落の入れ物は開いたままである。
        lazy_quote = after_quoted_paragraph and quoted and len(path) == matched
        page.quote_path = open_path if html_continues or lazy_quote else path
        # 引用の中の1列の表の区切りの行も表の行である。
        page.piped = page.piped or bool(TABLE_DELIMITER.fullmatch(inner.strip())
                                        or SPACED_TABLE_DELIMITER.fullmatch(inner))
    elif in_paragraph and not heading and not marker:
        # 引用で始まった段落の遅延継続の行のあいだ、引用の中の入れ物は開いたままである(ほかの段落の行の後は
        # 空のまま)。段落に割り込む HTML のブロックは空行まで続き、空行で入れ物を閉じる。
        page.quote_path = old_path
    page.para_quoted = quoted if marker or not in_paragraph else page.para_quoted or quoted
    page.prev_plain = not (heading or marker or page.para_quoted)
    if marker or not in_paragraph or (quote_line and not lazy_quote):
        # 新しい段落の初めの行でありうる(引用の外の段落の文の行は、前の段落の続きである。ただし見出しの下線で
        # ありうる行の次の行は下で見る)。段落でない行の後の行も、ここで読み直す。
        page.para_ref, page.para_unsure = bool(REFERENCE_DEFINITION.match(inner or "")), False
    elif after_underline:
        # Why: 見出しの下線でありうる行の次の行は、表示では新しい段落の初めの行でありうるので、定義の形なら
        # 定義の形で始まる段落と読む。前の読みは消さない(下線でなかった遅延継続の行は、定義のタイトルや
        # ラベルの途中でありうる)。
        page.para_ref = page.para_ref or bool(REFERENCE_DEFINITION.match(inner or ""))
    page.para_unsure = page.para_unsure or unsure
    page.quote_loose = bool(page.in_paragraph and (loose or unsure))
    page.prev_underline = page.prev_underline or page.para_unsure
    # 段落の文に続く行で、いちばん内側の項目を閉じないなら、その行は同じ入れ物の段落に割り込む。
    interrupts = in_paragraph and not closes
    lazy = (in_paragraph and closes and not rest.startswith(">") and not heading
            and not _list_item(expanded, False))
    if lazy:
        # Why: HTML のブロックの行か見出しの下線でありうる行の後の行と、前の空行の後に表の行がありうる行(どれも
        # 前の行が段落と言い切れない)と、段落に割り込む HTML のブロックの開きの行は、表示では遅延継続に
        # ならず、項目を閉じていることがある。その行が閉じる項目は、前からある held の項目も _Shaky にする。
        # タグだけの行も、入れ物がすべて続かない行では遅延継続にならず、HTML のブロックを始めることがある。
        if page.in_html or after_pipe or after_underline or HTML_BLOCK_START.match(rest) or HTML_TAG_LINE.match(rest):
            page.held = [_Shaky(c) if c > width else c for c in (stack if page.held is None else page.held)]
        elif page.held is None:
            page.held = list(stack)
    elif page.held is not None:
        _base_after_pop(page.held, width)
    base = _base_after_pop(stack, width)
    if width >= base + 4:
        return INDENTED_CODE
    if setext:
        return None
    if HTML_TO_END.match(rest):
        return HTML_BLOCK_TO_END
    # タグだけの行(種類7)は、段落と同じ入れ物の中(項目を閉じず、引用の中の段落から出ない)なら段落の続き
    # で、それ以外は HTML のブロックを始める。前の空行の後に表の行がありうるときと、前の行が見出しの下線で
    # ありうるときは、段落と言い切れないので、ブロックを始めると読む(断る側)。
    continues = in_paragraph and not closes and not was_quoted and not after_pipe and not after_underline
    if HTML_BLOCK_START.match(rest) or (HTML_START.match(rest) and not continues):
        if not page.in_html:
            page.html_base = 0
        page.in_html = True
    if rest.startswith(">"):
        if tag_unsure:
            return TAG_AFTER_UNDERLINE
        # Why: 引用の中の段落は追わない。引用の中の項目は積まないので、番号の行も常に項目と読み、
        # 印の後ろの空白を断る側で確かめる。
        return INDENTED_CODE if _quoted_code(rest) else None
    if width and THEMATIC_BREAK.match(rest):
        return "an indented thematic break is not checked (write it at the start of the line)"
    item = _list_item(expanded, interrupts)
    if not item and interrupts and _list_item(expanded, False):
        return NUMBERED_AFTER_PARAGRAPH
    # HTML のブロックの中の番号の行は生の HTML で、項目として積まないので、断らない。
    if item and shaky and not page.in_html and _numbered_not_one(item):
        return NUMBERED_AFTER_PARAGRAPH
    if item:
        spaces = len(item.group(3))
        # Why: 印の後ろが空白だけの項目も空の項目で、中身の桁は印の後ろの空白の数によらない。
        if not spaces or not expanded[item.end():].strip():
            return EMPTY_ITEM
        if spaces > 4:
            return INDENTED_CODE
        column = width + len(item.group(2)) + spaces
        content = _innermost_content(expanded[item.end():])
        if content is None:
            return INDENTED_CODE
        if not content:
            return EMPTY_ITEM
        if content.startswith(">") and _quoted_code(content):
            return INDENTED_CODE
        if HTML_TO_END.match(content):
            return HTML_BLOCK_TO_END
        # 同じ行で入れ子にした項目(`- - a`)は、内側の項目の中身の桁も積む。
        columns = [column]
        nested = _list_item(expanded[column:], False)
        while nested:
            columns.append(columns[-1] + nested.end())
            nested = _list_item(expanded[columns[-1]:], False)
        column = columns[-1]
        # Why: HTML のブロックの中の `- a` は生の HTML で、項目ではない。字下げは外側から数え(断る側)、
        # 注釈の閉じの判定の held にだけ積む(これも断る側)。
        if page.in_html:
            if page.held is None:
                page.held = list(stack)
        else:
            stack.extend(columns)
        if page.held is not None:
            page.held.extend(_Shaky(c) if page.in_html else c for c in columns)
        # 項目の中身が HTML のブロックを始めれば、項目の中で HTML のブロックが始まり、その項目とともに終わる。
        # 中身が見出しや区切り線なら、次の行は段落の続きにならない(setext の下線と読まない)。
        if HTML_START.match(content):
            # Why: `search` は GitHub の描画系では HTML のブロックを始めないので(多めに読むだけ)、項目とともに
            # 終えると読まず、空行まで続くと読む(終えると、表示では開いている項目を閉じたと読み、見逃す)。
            if not page.in_html:
                page.html_base = column if HTML_BLOCK_START.match(content) or HTML_TAG_LINE.match(content) else 0
            page.in_html = True
        if ATX_HEADING.match(content) or THEMATIC_BREAK.match(content):
            page.in_paragraph = False
    return None


# ---------------------------------------------------------------- Scheme のブロック

def _skip(text, i):
    """Returns the index after the string, character, symbol in bars or comment at i, or None."""
    n, c = len(text), text[i]
    if c == ";":
        end = text.find("\n", i)
        return n if end < 0 else end
    if text.startswith("#|", i):
        level, i = 1, i + 2
        while i < n and level:
            if text.startswith("#|", i):
                level, i = level + 1, i + 2
            elif text.startswith("|#", i):
                level, i = level - 1, i + 2
            else:
                i += 1
        return i
    if text.startswith("#\\", i):
        i += 3
        while i < n and not (text[i].isspace() or text[i] in "()[]\";"):
            i += 1
        return i
    if c in "\"|":
        i += 1
        while i < n and text[i] != c:
            i += 2 if text[i] == "\\" else 1
        return min(i + 1, n)
    return None


DELIMITERS = "()[]\";'`,"


def _datum_end(text, i):
    """Returns the index after the datum that starts at or after i, skipping spaces and comments."""
    n = len(text)
    while i < n:
        if text[i].isspace():
            i += 1
        elif text[i] == ";" or text.startswith("#|", i):
            i = _skip(text, i)
        elif text.startswith("#;", i):
            i = _datum_end(text, i + 2)
        else:
            break
    if i >= n:
        return n
    if text.startswith(",@", i):
        return _datum_end(text, i + 2)
    if text[i] in "'`,":
        return _datum_end(text, i + 1)
    end = _skip(text, i)
    if end is not None:
        return end
    j = i
    while j < n and not (text[j].isspace() or text[j] in DELIMITERS):
        j += 1
    # リストと、ベクタ `#(` とバイトベクタ `#u8(` は括弧の対応まで読む。ほかの記号(`#t` など)の直後の
    # 括弧は別の式
    if j < n and text[j] in "([" and text[i:j] in ("", "#", "#u8"):
        depth = 0
        while j < n:
            end = _skip(text, j)
            if end is not None:
                j = end
                continue
            if text[j] in "([":
                depth += 1
            elif text[j] in ")]":
                depth -= 1
                if depth == 0:
                    return j + 1
            j += 1
        return n
    return max(j, i + 1)


def code_only(text, bars=False):
    """Returns the text with its strings, characters, comments and datum comments blanked out.

    `#;` の印は残し、消される式だけを空白にする。
    bars が真なら、縦棒で囲んだ記号(`|exit|`)は消さずに残す。
    """
    chars, i = list(text), 0

    def blank(start, end):
        for k in range(start, end):
            if chars[k] != "\n":
                chars[k] = " "

    while i < len(text):
        if text.startswith("#;", i):
            end = _datum_end(text, i + 2)
            blank(i + 2, end)
            i = end
            continue
        end = _skip(text, i)
        if end is None:
            i += 1
            continue
        if not (bars and text[i] == "|"):
            blank(i, end)
        i = end
    return "".join(chars)


def toplevel_forms(text):
    """Returns (start, end) of each list at the top level, skipping strings, characters and comments."""
    forms, i, n, depth, start = [], 0, len(text), 0, None
    while i < n:
        c = text[i]
        if text.startswith("#;", i):
            i += 2  # 続く式は式として数え、import かどうかは split_imports が前を見て決める
            continue
        end = _skip(text, i)
        if end is not None:
            i = end
            continue
        if c in "([":
            if depth == 0:
                start = i
            depth += 1
        elif c in ")]" and depth:
            depth -= 1
            if depth == 0:
                forms.append((start, i + 1))
        i += 1
    return forms


IMPORT_HEAD = re.compile(r"[(\[]\s*import[\s()\[\]]")
DATUM_PREFIXES = ("'", "`", ",", "@", "#")
EXIT_CALL = re.compile(r"(?<![^\s()\[\]'`,@])(\|?)(?:emergency-)?exit\1(?![^\s()\[\]])")


def calls_exit(block):
    """Tells whether the block names exit or emergency-exit outside strings and comments.

    手続きの定義の中で名前を使うだけのブロックも含む(呼ばれたかどうかは、実行しないと分からない)。
    """
    return bool(EXIT_CALL.search(code_only("\n".join(block.lines), bars=True)))


def split_imports(text):
    """Returns (the text with each top-level import blanked out, [(line, column, form text)])."""
    chars, imports, code = list(text), [], code_only(text)
    for start, end in toplevel_forms(text):
        # Why: `#;` で消した宣言や、quote したリストとベクタを前に集めると、宣言でないものが
        # 宣言として効き、残った前置きの記号が次の式にかかってしまう。
        before = code[:start].rstrip()
        commented = code[start] != text[start]  # `#;` で消した式は、code_only で空白になっている
        if IMPORT_HEAD.match(text, start) and not commented and before[-1:] not in DATUM_PREFIXES:
            line = text.count("\n", 0, start) + 1
            column = start - (text.rfind("\n", 0, start) + 1)
            imports.append((line, column, text[start:end]))
            for k in range(start, end):
                if chars[k] != "\n":
                    chars[k] = " "
    return "".join(chars), imports


def build_program(chain):
    """Joins the blocks into one program with every import first, and maps its lines back.

    戻り値は (プログラムの文字列, 行の対応)。行の対応の k 番目(0から)は、プログラムの
    k+1 行目が、chain の何番目のブロックの何行目かを示す。import 宣言は、元の桁を保つよう
    先頭に空白を足して前に集め、元の場所は空白に置き換える(残りの式の行と桁が変わらない)。
    """
    head, body, head_map, body_map = [], [], [], []
    for index, block in enumerate(chain):
        text = "\n".join(block.lines)
        blanked, imports = split_imports(text)
        for line, column, form in imports:
            for offset, part in enumerate(form.split("\n")):
                head.append(" " * column + part if offset == 0 else part)
                head_map.append((index, line + offset))
        for k, part in enumerate(blanked.split("\n")):
            body.append(part)
            body_map.append((index, k + 1))
    return "\n".join(head + body) + "\n", head_map + body_map


ERROR_HEAD = re.compile(r"error: (?:\S*/)?prog\.scm(?::(\d+):(\d+))?: ")


def relocate_error(stderr, line_map):
    """Rewrites the program position of the first error line to the line and column in its block."""
    lines = stderr.split("\n")
    for k, line in enumerate(lines):
        m = ERROR_HEAD.match(line)
        if m:
            where = ""
            if m.group(1) and 0 < int(m.group(1)) <= len(line_map):
                where = f"{line_map[int(m.group(1)) - 1][1]}:{m.group(2)}: "
            lines[k] = "error: " + where + line[m.end():]
            break
    return "\n".join(lines)


def normalize(text):
    """Drops trailing spaces on each line and the blank lines at the end (a page cannot show them)."""
    lines = [s.rstrip() for s in text.replace("\r\n", "\n").split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def _join(text, more):
    if not more:
        return text
    return (text if not text or text.endswith("\n") else text + "\n") + more


def _short(text):
    text = repr(text)
    return text if len(text) <= REPORT_WIDTH else text[:REPORT_WIDTH] + "..."


def _differs(what, expected, actual):
    return f"{what} differs: expected {_short(expected)}, got {_short(actual)}"


def _delta(before, now, failed, loose=False):
    """Returns what the run added after the output of the earlier blocks, or None if that output changed.

    失敗した実行の出力が前の出力の途中で終わるのは、変化ではない(前に集めた import 宣言の誤り
    などは、前のブロックの式より先に止まる)。
    """
    if now.startswith(before):
        return now[len(before):]
    if failed and before.startswith(now):
        return ""
    if failed and loose:
        # Why: 前のブロックが標準エラーに書いた後で、前に集めた import 宣言の誤りなどで先に止まると、
        # 標準エラーは誤りの説明だけになる。行の単位の共通の頭より後ろを、このブロックの分とする
        # (文字の単位だと、前の行と頭の文字が同じ `error` の行が削られる)。
        old, new = before.splitlines(keepends=True), now.splitlines(keepends=True)
        same = len(os.path.commonprefix([old, new]))
        return "".join(new[same:])
    return None


def check_scheme_blocks(page, cmd, timeout):
    """Runs the scheme blocks of a page as one growing session and compares their output."""
    carried, before, before_err = [], "", ""
    for block in page.blocks:
        if block.kind != "scheme" or block.file is not None:
            continue
        if block.fresh:
            carried, before, before_err = [], "", ""
        program, line_map = build_program(carried + [block])
        with tempfile.TemporaryDirectory(prefix="doccheck-") as tmp:
            Path(tmp, "prog.scm").write_text(program, encoding="utf-8")
            run = execute([*cmd, "prog.scm"], tmp, timeout)
        if run.error:
            page.problem(block.line, f"cannot run the command: {run.error}")
            return
        if run.timed_out:
            page.problem(block.line, f"timed out after {timeout}s")
            continue
        actual = _delta(before, run.stdout, run.exit != 0)
        errors = _delta(before_err, run.stderr, run.exit != 0, loose=True)
        if actual is None or errors is None:
            page.problem(block.line, "the output of the earlier blocks changed when run again "
                                     "(the examples must be deterministic)")
            continue
        actual = _join(actual, relocate_error(errors, line_map).rstrip("\n"))
        if run.exit:
            actual = _join(actual, f"[exit {run.exit}]")
        expected = "\n".join(block.output.lines) if block.output else ""
        if normalize(actual) != normalize(expected):
            page.problem(block.line, _differs("output", normalize(expected), normalize(actual)))
        # Why: exit を呼ぶブロックは、終了コード 0 でも積まない。積むと、後のブロックの式に
        # 実行が届かないまま、何も出力しないことが期待どおりと判定される。
        if run.exit == 0 and not calls_exit(block):
            carried.append(block)
            before, before_err = run.stdout, run.stderr


# ---------------------------------------------------------------- console のブロック

def check_console_blocks(page, cmd, name, timeout):
    """Writes the file blocks of a page and runs its console blocks in one directory."""
    if not any(b.kind == "console" or b.file for b in page.blocks):
        return
    for index, block in enumerate(page.blocks):
        if block.kind == "scheme" and block.file and not _used_later(page.blocks[index + 1:], block.file):
            page.problem(block.line, f"the file block {block.file} is not used by any console command "
                                     "on this page, so it never runs")
    with tempfile.TemporaryDirectory(prefix="doccheck-") as tmp:
        bin_dir, work = Path(tmp, "bin"), Path(tmp, "work")
        bin_dir.mkdir()
        work.mkdir()
        wrapper = bin_dir / name
        wrapper.write_text(f"#!/bin/sh\nexec {shlex.join(cmd)} \"$@\"\n", encoding="utf-8")
        wrapper.chmod(0o755)
        for block in page.blocks:
            if block.file:
                (work / block.file).write_text("\n".join(block.lines) + "\n", encoding="utf-8")
            elif block.kind == "console":
                _run_console(page, block, work, bin_dir, timeout)


def _used_later(blocks, name):
    """Tells whether a console command names the file before a later block replaces it."""
    for block in blocks:
        if block.file == name:
            return False
        if block.kind == "console" and any(name in _words(line[2:]) for line in block.lines if line.startswith("$ ")):
            return True
    return False


def _without_shell_comment(command):
    """Returns the command without its shell comment, which starts at an unquoted `#` at the start of a word.

    引用符の中と、`\\` で守った `#` は注釈ではない。注釈の中の引用符は、引用の始まりではない。
    """
    quote, i, word_start, tick, depth = None, 0, True, False, 0
    while i < len(command):
        c = command[i]
        if quote:
            if c == quote:
                quote = None
            elif c == "\\" and quote == '"':
                i += 1
            elif c == "`" and quote == "'":
                # 単引用符の中のバッククォートは文字で、_words で語を割らないよう別の文字に置き換える。
                command = command[:i] + "\x01" + command[i + 1:]
        elif c == "#" and word_start:
            end = command.find("`", i) if tick else -1
            if end < 0:
                return command[:i]
            # バッククォートのコマンド置換の中の注釈は、閉じのバッククォートで終わる。
            command = command[:i] + command[end:]
            continue
        elif c == "\\":
            i += 1  # 守った文字(空白も)は、語の区切りにならない
        elif c in "'\"":
            quote = c
        elif c == "`":
            tick = not tick
        elif c == "(" and (depth or command[i - 1:i] == "$"):
            depth += 1
        elif c == ")" and depth:
            depth -= 1
            i += 1
            word_start = False  # `$(...)` の閉じの後ろは、同じ語の続きである
            continue
        # 開きのバッククォートの後ろは語の頭で、閉じの後ろは同じ語の続きである。
        word_start = not quote and (c.isspace() or c in ";|&<>()" or (c == "`" and tick))
        i += 1
    return command


def _words(command):
    """Returns the words of a shell command, split at shell operators, with paths reduced to file names."""
    command = _without_shell_comment(command)
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        lexer.commenters = ""  # 注釈は先に除いた
        tokens = list(lexer)
    except ValueError:
        tokens = re.split(r"[\s;|&<>()]+", command)
    # バッククォートのコマンド置換の端は、語の区切りと同じに扱う(`` `cat a.scm` `` の a.scm)。
    return {part.rsplit("/", 1)[-1] for t in tokens for part in t.split("`") if part}


def _run_console(page, block, work, bin_dir, timeout):
    steps = []
    for line in block.lines:
        if line.startswith("$ "):
            steps.append((line[2:], []))
        elif steps:
            steps[-1][1].append(line)
        elif line.strip():
            page.problem(block.line, "a console block must start with a command line beginning with '$ '")
            return
    for command, expected in steps:
        run = execute(["sh", "-c", command], work, timeout, merge=True, path=bin_dir)
        if run.error:
            page.problem(block.line, f"$ {command}: cannot run the command: {run.error}")
            continue
        if run.timed_out:
            page.problem(block.line, f"$ {command}: timed out after {timeout}s")
            continue
        actual = _join(run.stdout, f"[exit {run.exit}]" if run.exit else "")
        want = normalize("\n".join(expected))
        if normalize(actual) != want:
            page.problem(block.line, f"$ {command}: " + _differs("output", want, normalize(actual)))


# ---------------------------------------------------------------- プログラム集

def _read_exclusions(path, programs):
    excluded, problems = set(), []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").split("\n"), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) < 2:
            problems.append(f"{path}:{n}: no reason given for excluding {parts[0]}")
        elif parts[0] not in programs:
            problems.append(f"{path}:{n}: no program {parts[0]} to exclude")
        else:
            excluded.add(parts[0])
    return excluded, problems


def check_programs(root, cmd, timeout, portable_only=False, exclude=None, linked=None):
    """Runs each program of the collection in an empty directory and compares stdout, stderr and the exit code.

    戻り値は (問題, 走らせた本数, 除いた本数)。
    """
    directory = root / "programs"
    problems, ran, skipped = [], 0, 0
    if not directory.is_dir():
        return problems, ran, skipped
    programs = sorted(p.stem for p in directory.glob("*.scm"))
    for entry in sorted(directory.iterdir()):
        rel = f"programs/{entry.name}"
        if entry.name == "README.md":
            continue
        if entry.is_dir():
            if not entry.name.endswith(".files"):
                problems.append(f"{rel}: not a program directory (name it <program>.files)")
            elif entry.name[:-len(".files")] not in programs:
                problems.append(f"{rel}: no {entry.name[:-len('.files')]}.scm for these files")
        elif entry.suffix == ".scm":
            if not entry.with_suffix(".out").exists():
                problems.append(f"{rel}: no .out with the expected output")
            if linked is not None and entry.resolve() not in linked:
                problems.append(f"{rel}: not linked from programs/README.md")
        elif entry.suffix in PROGRAM_SIDECARS:
            if entry.stem not in programs:
                problems.append(f"{rel}: no {entry.stem}.scm for this file")
        else:
            problems.append(f"{rel}: not a program file (put data in <program>.files/)")
    excluded = set()
    if exclude:
        excluded, more = _read_exclusions(exclude, programs)
        problems += more
    for stem in programs:
        scm = directory / f"{stem}.scm"
        out = scm.with_suffix(".out")
        files = directory / f"{stem}.files"
        sidecars = [scm.with_suffix(s) for s in (".args", ".in")]
        needs_host = any(p.exists() for p in sidecars) or files.is_dir()
        if not out.exists():
            continue
        if stem in excluded or (portable_only and needs_host):
            skipped += 1
            continue
        ran += 1
        problems += _run_program(scm, out, files, timeout, cmd)
    return problems, ran, skipped


def _run_program(scm, out, files, timeout, cmd):
    rel = f"programs/{scm.name}"
    args_file, in_file, err_file = (scm.with_suffix(s) for s in (".args", ".in", ".err"))
    args = args_file.read_text(encoding="utf-8").splitlines() if args_file.exists() else []
    stdin = in_file.read_bytes() if in_file.exists() else b""
    with tempfile.TemporaryDirectory(prefix="doccheck-") as tmp:
        if files.is_dir():
            shutil.copytree(files, tmp, dirs_exist_ok=True)
        shutil.copyfile(scm, Path(tmp, scm.name))
        run = execute([*cmd, scm.name, *args], tmp, timeout, stdin=stdin)
    if run.error:
        return [f"{rel}: cannot run the command: {run.error}"]
    if run.timed_out:
        return [f"{rel}: timed out after {timeout}s"]
    expected = out.read_text(encoding="utf-8")
    m = EXIT_AT_END.search(expected)
    code = int(m.group(1)) if m else 0
    expected = expected[:m.start()] if m else expected
    problems = []
    if run.stdout != expected:
        problems.append(f"{rel}: " + _differs(f"stdout ({out.name})", expected, run.stdout))
    want_err = err_file.read_text(encoding="utf-8") if err_file.exists() else ""
    if run.stderr != want_err:
        problems.append(f"{rel}: " + _differs(f"stderr ({err_file.name if err_file.exists() else 'empty'})",
                                               want_err, run.stderr))
    if run.exit != code:
        problems.append(f"{rel}: exit code {run.exit}, expected {code}")
    return problems


# ---------------------------------------------------------------- 索引

SEPARATOR_ROW = re.compile(r"\|?\s*:?-{3,}")


def index_entries(path):
    """Returns [(identifier, line)] from the first column of the tables on an index page."""
    entries, rows, fenced, state = [], [], False, Page(path, "")
    for n, line in enumerate(path.read_text(encoding="utf-8").split("\n"), 1):
        if not fenced and _hide_comments(state, line)[1]:
            continue  # HTML の注釈の中の行は表示されない
        if line.startswith("```"):
            fenced = not fenced
        if not fenced and line.startswith("|"):
            rows.append((n, line))
    for k, (n, line) in enumerate(rows):
        if SEPARATOR_ROW.match(line):
            continue
        if k + 1 < len(rows) and rows[k + 1][0] == n + 1 and SEPARATOR_ROW.match(rows[k + 1][1]):
            continue  # 見出しの行
        cells = re.split(r"(?<!\\)\|", line.strip())
        m = re.search(r"`([^`]+)`", cells[1] if len(cells) > 1 else "")
        if m:
            entries.append((m.group(1), n))
    return entries


def check_index(root, identifiers):
    """Checks that each index page lists exactly the identifiers of its library."""
    problems = []
    lists = {p.stem: p for p in sorted(Path(identifiers).glob("*.txt"))}
    if not lists:
        return [f"{identifiers}: no identifier lists"]
    for lib, path in lists.items():
        page = root / "reference" / f"scheme-{lib}.md"
        rel = f"reference/scheme-{lib}.md"
        names = [s.strip() for s in path.read_text(encoding="utf-8").split("\n")
                 if s.strip() and not s.startswith(";")]
        if not page.exists():
            problems.append(f"{rel}: missing (the index of {path.name})")
            continue
        entries = index_entries(page)
        found = {name for name, _ in entries}
        problems += [f"{rel}: `{name}` is missing from the index" for name in names if name not in found]
        problems += [f"{rel}:{n}: `{name}` is not in the identifier list {path.name}"
                     for name, n in entries if name not in names]
    for page in sorted((root / "reference").glob("scheme-*.md")):
        if page.stem[len("scheme-"):] not in lists:
            problems.append(f"reference/{page.name}: no identifier list {page.stem[len('scheme-'):]}.txt")
    return problems


# ---------------------------------------------------------------- 構成とリンク

def _is_data(rel: Path):
    return any(part.endswith(".files") or part == "__pycache__" for part in rel.parts)


def manual_pages(root):
    return [p for p in sorted(root.rglob("*.md")) if not _is_data(p.relative_to(root))]


def check_links(pages):
    """Checks relative links and returns {page path: the set of resolved targets it links to}.

    ディレクトリへのリンクは、その `README.md` へのリンクとして数える(GitHub はそれを表示する)。
    """
    edges = {}
    for page in pages:
        targets = edges.setdefault(page.path.resolve(), set())
        for line, target in page.links:
            if re.match(r"[A-Za-z][A-Za-z0-9+.-]*:", target) or target.startswith("#"):
                continue
            path = urllib.parse.unquote(target.split("#", 1)[0])
            resolved = (page.path.parent / path).resolve()
            if not resolved.exists():
                page.problem(line, f"the link target {target} does not exist")
                continue
            targets.add(resolved / "README.md" if resolved.is_dir() else resolved)
    return edges


def check_structure(root, pages, edges):
    """Checks the required pages and that every page is reachable by links from the entry."""
    problems = [f"{name}: missing" for name in ["README.md", *(f"{p}/README.md" for p in PARTS)]
                if not (root / name).exists()]
    top = (root / "README.md").resolve()
    reached, todo = {top}, [top]
    while todo:
        for target in edges.get(todo.pop(), ()):
            if target not in reached:
                reached.add(target)
                todo.append(target)
    problems += [f"{p.rel}: not reachable by links from README.md" for p in pages
                 if p.path.resolve() not in reached]
    return problems


def _readme_links(root):
    readme = root / "programs" / "README.md"
    if not readme.exists():
        return set()
    page = parse_page(readme, "programs/README.md")
    return {(readme.parent / urllib.parse.unquote(t.split("#", 1)[0])).resolve() for _, t in page.links}


def _program_counts(problems, ran, skipped, programs_only, min_programs, notes):
    if notes is not None:
        notes.append(f"programs: {ran} run, {skipped} skipped")
    if programs_only and ran == 0:
        problems.append("programs: no program ran (check the directory and the options)")
    if ran < min_programs:
        problems.append(f"programs: {ran} program(s) ran, expected at least {min_programs}")
    return problems


# ---------------------------------------------------------------- まとめ

def check(root, cmd, identifiers=None, name=DEFAULT_NAME, timeout=DEFAULT_TIMEOUT,
          programs_only=False, portable_only=False, exclude=None, min_programs=0, notes=None):
    """Runs every check on the manual at root and returns the problems as "path:line: text".

    notes に list を渡すと、問題ではない報告(走らせたプログラムの本数)を足す。
    """
    root = Path(root).resolve()
    if not root.is_dir():
        return [f"{root}: no such directory"]
    cmd = resolve_command(shlex.split(cmd) if isinstance(cmd, str) else list(cmd))
    if programs_only:
        found = check_programs(root, cmd, timeout, portable_only, exclude, linked=None)
        return _program_counts(*found, programs_only, min_programs, notes)
    pages = [parse_page(p, p.relative_to(root).as_posix()) for p in manual_pages(root)]
    edges = check_links(pages)
    problems = []
    for page in pages:
        check_scheme_blocks(page, cmd, timeout)
        check_console_blocks(page, cmd, name, timeout)
        problems += page.problems
    problems += check_structure(root, pages, edges)
    problems += check_index(root, identifiers or default_identifiers())
    found = check_programs(root, cmd, timeout, portable_only, exclude, linked=_readme_links(root))
    return problems + _program_counts(*found, programs_only, min_programs, notes)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run the examples and programs of the user manual.")
    parser.add_argument("--cmd", required=True, help="the command that runs a program file")
    parser.add_argument("--name", default=DEFAULT_NAME, help="the program name in console blocks")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="seconds for each run")
    parser.add_argument("--identifiers", type=Path, help="the directory of the identifier lists")
    parser.add_argument("--programs-only", action="store_true", help="check only the program collection")
    parser.add_argument("--portable-only", action="store_true",
                        help="skip programs with .args, .in or .files (for hosts without them)")
    parser.add_argument("--exclude", type=Path, help="a file of '<program> <reason>' lines to skip")
    parser.add_argument("--min-programs", type=int, default=0,
                        help="report a problem when fewer programs than this ran")
    parser.add_argument("manual", type=Path, help="the directory of the manual")
    args = parser.parse_args(argv)
    notes = []
    problems = check(args.manual, args.cmd, identifiers=args.identifiers, name=args.name,
                     timeout=args.timeout, programs_only=args.programs_only,
                     portable_only=args.portable_only, exclude=args.exclude,
                     min_programs=args.min_programs, notes=notes)
    for note in notes:
        print(note)
    for p in problems:
        print(p)
    print(f"doccheck: {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
