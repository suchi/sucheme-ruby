#!/usr/bin/env python3
"""Run the acceptance tests against a Scheme implementation through its command line.

使い方(リポジトリの根から。CMD は、プログラムのファイルを1つ引数に取る実行のコマンド):

  python3 <このディレクトリ>/run_acceptance.py --cmd "CMD" [--json FILE] [--baseline FILE] [--timeout SEC] SUITE

SUITE は次のどれか。

- probes: probes/ の受け入れプローブ。合格の基準は、判定のあるプローブ(kind: check)がすべて合格すること。
- identifiers: identifiers/ の R7RS-small の必須識別子。合格の基準は、すべて使えること。
- r7rs: vendor/r7rs-tests.scm の準拠テスト。外側の群の下の節ごとに、別のプログラムとして走らせる。
  合格の基準は、すべての節が最後まで走り、落ちたテストと誤りが0件であること。
- bench: bench/ のベンチマーク。出力が正しいことを確かめ、実行時間の中央値を出す(基準は計画で決める)。
- all: probes・identifiers・r7rs をまとめて走らせる(bench は含めない)。

--no-prelude を付けると、前置きの import 宣言を足さずに走らせる。import 宣言に対応する前の、
途中の進み具合を測るための形で、この形の結果は基準を満たしたことにならない(met は常に偽)。

どの実装にも、同じ前置き(R7RS の import 宣言)を足したプログラムを与える。実装の側に要るのは、
cli-contract.md の約束(`CMD <ファイル>` でプログラムを走らせ、標準出力に書き、終了コードを返す)だけである。
終了コードは、選んだ SUITE の基準をすべて満たせば 0、満たさなければ 1 である。--baseline を付けたときは、
基準ではなく前の記録からの後退で決まる(後退がなければ 0)。この 0 は、基準を満たした印ではない。

標準ライブラリだけで書く。Linux と macOS で動く(メモリの上限の見張りは /proc のある Linux だけで効く)。
"""
import argparse
import hashlib
import json
import os
import re
import resource
import selectors
import shlex
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
STANDARDS = {"r5rs", "r7rs", "none"}
KINDS = {"check", "observe"}
PRELUDE_KINDS = {"r7rs", "r5rs", "none"}

R7RS_LIBRARIES = ["base", "case-lambda", "char", "complex", "cxr", "eval", "file", "inexact",
                  "lazy", "load", "process-context", "read", "repl", "time", "write"]
PRELUDES = {
    "r7rs": "(import " + " ".join(f"(scheme {lib})" for lib in R7RS_LIBRARIES) + ")",
    "r5rs": "(import (scheme r5rs))",
}

# 準拠テストのファイルの SHA-256。vendor/README.md の取得の記録と同じ版である。
SUITE_SHA256 = "004d215a38f990bbf2bfaa8b4a395aa59ef98d155096f8e31cc361b7812f7d6a"

# `include` と `include-ci` のために、プログラムの隣に置くファイル。`include-ci` のほうは、
# 大文字で書き、畳み込まなければ読めないようにする。
INCLUDED_FILE = ("inc.scm", "(define included-value 7)\n")
INCLUDED_CI_FILE = ("inc-ci.scm", "(DEFINE INCLUDED-VALUE 7)\n")

DEFAULT_TIMEOUT = 60.0
# --timeout を省いたときの、プログラム1本あたりの制限時間(秒)。
SUITE_TIMEOUTS = {"probes": DEFAULT_TIMEOUT, "identifiers": DEFAULT_TIMEOUT, "r7rs": 120.0, "bench": 300.0}
OUTPUT_LIMIT = 256 * 1024
MEMORY_LIMIT = 2 * 1024 ** 3   # 常駐メモリ(VmRSS)がこれを超えたら止める
STACK_LIMIT = 8 * 1024 ** 2    # スタックの上限(RLIMIT_STACK)。結果が環境で変わらないよう固定する

# 構文キーワードの使用例: 名前 -> (プログラムの本体, 期待する標準出力)。
SYNTAX_SNIPPETS = {
    # `_` はパターン変数ではないので、テンプレートの `'_` はシンボル `_` のまま残る(R7RS 4.3.2)。
    "_": ("(define-syntax m (syntax-rules () ((m _) '_))) (display (m 1))", "_"),
    "...": ("(define-syntax m (syntax-rules () ((_ x ...) (list x ...)))) (display (m 1 2))", "(1 2)"),
    "=>": ("(display (cond ((assv 1 '((1 . 2))) => cdr) (else 0)))", "2"),
    "else": ("(display (cond (#f 1) (else 2)))", "2"),
    "and": ("(display (and 1 2))", "2"),
    "begin": ("(display (begin 1 2))", "2"),
    "case": ("(display (case 2 ((1) 'a) ((2) 'b)))", "b"),
    "case-lambda": ("(display ((case-lambda ((x) 1) ((x y) 2)) 1 2))", "2"),
    "cond": ("(display (cond (#f 1) (#t 2)))", "2"),
    "cond-expand": ("(display (cond-expand (else 1)))", "1"),
    "define": ("(define x 1) (display x)", "1"),
    "define-record-type": ("(define-record-type pt (mk a) pt? (a pa)) (display (pa (mk 1)))", "1"),
    "define-syntax": ("(define-syntax m (syntax-rules () ((_) 1))) (display (m))", "1"),
    "define-values": ("(define-values (a b) (values 1 2)) (display (+ a b))", "3"),
    "delay": ("(display (force (delay 1)))", "1"),
    "delay-force": ("(display (force (delay-force (delay 1))))", "1"),
    "do": ("(display (do ((i 0 (+ i 1))) ((= i 3) i)))", "3"),
    "guard": ("(display (guard (e (#t e)) (raise 1)))", "1"),
    "if": ("(display (if #t 1 2))", "1"),
    "include": ('(include "inc.scm") (display included-value)', "7"),
    "include-ci": ('(include-ci "inc-ci.scm") (display included-value)', "7"),
    "lambda": ("(display ((lambda (x) x) 1))", "1"),
    "let": ("(display (let ((x 1)) x))", "1"),
    "let*": ("(display (let* ((x 1) (y x)) y))", "1"),
    "let*-values": ("(display (let*-values (((a b) (values 1 2)) ((c) (values a))) (+ b c)))", "3"),
    "let-syntax": ("(display (let-syntax ((m (syntax-rules () ((_) 1)))) (m)))", "1"),
    "let-values": ("(display (let-values (((a b) (values 1 2))) (+ a b)))", "3"),
    "letrec": ("(display (letrec ((f (lambda (n) (if (= n 0) 1 (f (- n 1)))))) (f 3)))", "1"),
    "letrec*": ("(display (letrec* ((a 1) (b (+ a 1))) b))", "2"),
    "letrec-syntax": ("(display (letrec-syntax ((m (syntax-rules () ((_) 1)))) (m)))", "1"),
    "or": ("(display (or #f 2))", "2"),
    "parameterize": ("(define p (make-parameter 1)) (display (parameterize ((p 2)) (p)))", "2"),
    "quasiquote": ("(display (quasiquote (1 2)))", "(1 2)"),
    "quote": ("(display (quote a))", "a"),
    "set!": ("(define x 1) (set! x 2) (display x)", "2"),
    # 展開の時点の誤りであることを確かめるため、実行されない位置で使う。
    "syntax-error": ('(define-syntax m (syntax-rules () ((_) (syntax-error "sx-err-7f3")))) (if #f (m))', ""),
    "syntax-rules": ("(define-syntax m (syntax-rules () ((_ a) a))) (display (m 1))", "1"),
    "unless": ("(unless #f (display 1))", "1"),
    "unquote": ("(display `(1 ,(+ 1 1)))", "(1 2)"),
    "unquote-splicing": ("(display `(1 ,@(list 2 3)))", "(1 2 3)"),
    "when": ("(when #t (display 1))", "1"),
}

# 実行時の誤りで有無を確かめる構文キーワード: 名前 -> 標準エラーに出るはずの目印。
# Why: syntax-error は展開されたときに誤りを報告するだけなので、標準出力では判定できない。
ERROR_SNIPPETS = {"syntax-error": "sx-err-7f3"}

# 準拠テストが使う (chibi test) の形式を、移植可能な R7RS で定義する代わりの実装。
# 結果は ";;KIT <状態> <式>" の行で標準出力に書き、節の最後に ";;KIT done" を書く。
# 不正確な数は、相対の差が kit-epsilon 未満なら合うとみなす。期待した値の式は、誤りを捕まえる
# 枠の外で評価する。
SHIM = r"""
(define (kit-report status form)
  (newline) (display ";;KIT ") (display status) (display " ") (write form) (newline))
(define (kit-outcome thunk)
  (call-with-current-continuation
   (lambda (k)
     (with-exception-handler
      (lambda (c) (k (cons 'raised c)))
      (lambda () (cons 'value (thunk)))))))
(define kit-epsilon 1e-5)
(define (kit-close? x y)
  (let ((near (if (> (abs x) (abs y)) y x))
        (far (if (> (abs x) (abs y)) x y)))
    (if (zero? near)
        (< (abs far) kit-epsilon)
        (< (abs (/ (- near far) far)) kit-epsilon))))
(define (kit-nan? x) (and (real? x) (not (= x x))))
(define (kit-match? expected actual)
  (cond ((equal? expected actual) #t)
        ((kit-nan? expected) (kit-nan? actual))
        ((real? expected)
         (and (inexact? expected) (real? actual) (kit-close? expected actual)))
        ((complex? expected)
         (and (complex? actual)
              (kit-match? (real-part expected) (real-part actual))
              (kit-match? (imag-part expected) (imag-part actual))))
        (else #f)))
(define (kit-run form expected thunk)
  (let ((outcome (kit-outcome thunk)))
    (cond ((eq? (car outcome) 'raised) (kit-report "error" form))
          ((kit-match? expected (cdr outcome)) (kit-report "pass" form))
          (else (kit-report "fail" form)))))
(define (kit-run-error form thunk)
  (if (eq? (car (kit-outcome thunk)) 'raised)
      (kit-report "pass" form)
      (kit-report "fail" form)))
(define-syntax test
  (syntax-rules ()
    ((_ expected expr) (kit-run 'expr expected (lambda () expr)))))
(define-syntax test-assert
  (syntax-rules ()
    ((_ expr) (kit-run 'expr #t (lambda () (if expr #t #f))))
    ((_ name expr) (kit-run 'expr #t (lambda () (if expr #t #f))))))
(define-syntax test-error
  (syntax-rules ()
    ((_ expr) (kit-run-error 'expr (lambda () expr)))))
(define-syntax test-values
  (syntax-rules ()
    ((_ expected expr)
     (kit-run 'expr
              (call-with-values (lambda () expected) list)
              (lambda () (call-with-values (lambda () expr) list))))))
(define (test-begin . name) #f)
(define (test-end . name) #f)
(define (kit-section-done) (newline) (display ";;KIT done") (newline))
"""


@dataclass
class Probe:
    id: str
    title: str
    standard: str
    kind: str
    prelude: str
    expect: str | None
    expect_exit: int
    body: str


@dataclass
class Run:
    stdout: str
    stderr: str
    exit: int | None
    timed_out: bool
    truncated: bool = False  # 標準出力が上限を超え、実行を止めた
    seconds: float = 0.0
    memory: bool = False  # 常駐メモリが上限を超え、実行を止めた
    runner_error: str | None = None  # 実行のコマンドを起動できなかった


@dataclass
class Section:
    name: str
    forms: list


# ---------------------------------------------------------------- 純粋な関数

def parse_probe(text, probe_id):
    """Parse the `;;; key: value` header of a probe or benchmark file.

    ヘッダ: title、standard(r5rs | r7rs | none)、kind(check | observe。既定は check)、
    prelude(r7rs | r5rs | none。既定は standard が r5rs なら r5rs、それ以外は r7rs)、
    expect(期待する出力の1行。複数行は繰り返す)、expect-exit(既定は 0)。
    """
    meta, expect = {}, []
    for line in text.splitlines():
        if not line.startswith(";;; "):
            continue
        key, sep, value = line[4:].partition(":")
        if not sep:
            continue
        key, value = key.strip(), value.removeprefix(" ")
        if key == "expect":
            expect.append(value.rstrip())
        else:
            meta[key] = value.strip()
    kind = meta.get("kind", "check")
    standard = meta.get("standard")
    prelude = meta.get("prelude", "r5rs" if standard == "r5rs" else "r7rs")
    if kind not in KINDS or standard not in STANDARDS or prelude not in PRELUDE_KINDS:
        raise ValueError(f"{probe_id}: bad header (kind={kind}, standard={standard}, prelude={prelude})")
    if kind == "check" and not expect:
        raise ValueError(f"{probe_id}: a check program needs at least one ';;; expect:' line")
    return Probe(id=probe_id, title=meta.get("title", probe_id), standard=standard, kind=kind,
                 prelude=prelude, expect="\n".join(expect) if expect else None,
                 expect_exit=int(meta.get("expect-exit", 0)), body=text)


def build_program(body, prelude_kind, prelude=True):
    """Put the import declaration of the prelude kind in front of the body (unless `prelude` is false)."""
    text = PRELUDES.get(prelude_kind) if prelude else None
    return f"{text}\n{body}" if text else body


# R7RS 7.1.1 の文字の名前。#\x<16進> の表記を、名前か文字そのものの表記にそろえる。
_CHAR_NAMES = {0: "null", 7: "alarm", 8: "backspace", 9: "tab", 10: "newline", 13: "return",
               27: "escape", 32: "space", 127: "delete"}
_HEX_CHAR = re.compile(r'(?<!\\)#\\x([0-9A-Fa-f]+)(?=[\s()\[\]";|]|$)')


def _char_spelling(match):
    code = int(match.group(1), 16)
    if code in _CHAR_NAMES:
        return "#\\" + _CHAR_NAMES[code]
    if code > 0x10FFFF or 0xD800 <= code <= 0xDFFF:
        return match.group(0)
    char = chr(code)
    return "#\\" + char if char.isprintable() else f"#\\x{code:x}"


def normalize(output):
    """Drop CRs, trailing whitespace on each line, and blank lines at both ends; unify character spellings.

    R7RS では同じ文字を #\\a とも #\\x61 とも書ける(どちらも読み戻せる合法な表記)。
    印字の完全一致で比べるので、16進の表記を名前か文字そのものにそろえてから比べる。
    """
    lines = [line.rstrip() for line in output.replace("\r\n", "\n").split("\n")]
    return _HEX_CHAR.sub(_char_spelling, "\n".join(lines).strip("\n"))


def judge(probe, run):
    """Return pass / fail / error / timeout / crash / overflow / memory / runner_error / observed.

    合格しなかったとき、終了コードが 0 でも期待した値でもなければ error、それ以外は fail とする。
    """
    if run.runner_error:
        return "runner_error"
    if run.timed_out:
        return "timeout"
    if run.truncated:
        return "overflow"
    if run.memory:
        return "memory"
    if run.exit is not None and run.exit < 0:
        return "crash"
    if probe.kind == "observe":
        return "observed"
    if normalize(run.stdout) == normalize(probe.expect) and run.exit == probe.expect_exit:
        return "pass"
    if run.exit not in (0, probe.expect_exit):
        return "error"
    return "fail"


def identifier_program(name):
    """Return (program body, expected stdout) that shows `name` is available."""
    if name in SYNTAX_SNIPPETS:
        return SYNTAX_SNIPPETS[name]
    return f"(display (procedure? {name}))", "#t"


def judge_identifier(name, run):
    """Judge an identifier check; names in ERROR_SNIPPETS must fail with their marker on stderr."""
    if name in ERROR_SNIPPETS:
        crashed = run.exit is not None and run.exit < 0
        if run.runner_error or run.timed_out or run.truncated or run.memory or crashed:
            return judge(Probe(name, name, "r7rs", "check", "r7rs", "", 0, ""), run)
        if run.exit not in (0, None) and ERROR_SNIPPETS[name] in run.stderr:
            return "pass"
        return "fail" if run.exit == 0 else "error"
    body, expect = identifier_program(name)
    return judge(Probe(name, name, "r7rs", "check", "r7rs", expect, 0, body), run)


_ABBREVIATIONS = {"'": "quote", "`": "quasiquote", ",": "unquote", ",@": "unquote-splicing"}


def identifier_imports(lib, name, body, libraries):
    """Return the import declaration for checking that `lib` exports `name`.

    調べる名前は調べるライブラリからだけ入れる。ほかのライブラリからは、本体が使う補助の名前
    (display、procedure? など)だけを only で入れる。全部の標準ライブラリを入れると、名前を
    別のライブラリから誤って公開している実装も合格してしまう。(scheme r5rs) はそれだけで足りる。
    """
    if lib == "r5rs":
        return PRELUDES["r5rs"]
    words = set(re.findall(r"[^\s()'`,\"]+", body))
    words |= {full for abbr, full in _ABBREVIATIONS.items() if abbr in body}
    words -= set(libraries.get(lib, ())) | {name}
    parts = [f"(scheme {lib})"]
    for other in R7RS_LIBRARIES:
        helpers = sorted(words & set(libraries.get(other, ())))
        words -= set(helpers)
        if other != lib and helpers:
            parts.append(f"(only (scheme {other}) {' '.join(helpers)})")
    return "(import " + " ".join(parts) + ")"


_DELIMITERS = set(" \t\r\n\f()[]\";|")


def _skip_block_comment(text, i):
    """Return the index after the `#| ... |#` comment starting at `i` (comments nest)."""
    depth, i = 1, i + 2
    while depth:
        if i >= len(text):
            raise ValueError("unterminated block comment")
        if text.startswith("#|", i):
            depth, i = depth + 1, i + 2
        elif text.startswith("|#", i):
            depth, i = depth - 1, i + 2
        else:
            i += 1
    return i


def _skip_atmosphere(text, i):
    """Skip whitespace, line comments, block comments and datum comments; return the next index."""
    while i < len(text):
        c = text[i]
        if c.isspace():
            i += 1
        elif c == ";":
            nl = text.find("\n", i)
            i = len(text) if nl < 0 else nl + 1
        elif text.startswith("#|", i):
            i = _skip_block_comment(text, i)
        elif text.startswith("#;", i):
            i = _datum_end(text, _skip_atmosphere(text, i + 2))
        else:
            break
    return i


def _datum_end(text, i):
    """Return the index just after the datum that starts at `i`."""
    if i >= len(text):
        raise ValueError("expected a datum at the end of the text")
    c = text[i]
    if c in "'`":
        return _datum_end(text, _skip_atmosphere(text, i + 1))
    if c == ",":
        j = i + 2 if text.startswith(",@", i) else i + 1
        return _datum_end(text, _skip_atmosphere(text, j))
    label = re.match(r"#\d+=", text[i:i + 24])
    if label:
        return _datum_end(text, i + label.end())
    if c in "([" or text.startswith("#(", i) or text.startswith("#u8(", i):
        close = "]" if c == "[" else ")"
        j = text.index("(", i) + 1 if c not in "([" else i + 1
        while True:
            j = _skip_atmosphere(text, j)
            if j >= len(text):
                raise ValueError("unbalanced parentheses")
            if text[j] in ")]":
                if text[j] != close:
                    raise ValueError("mismatched closing bracket")
                return j + 1
            j = _datum_end(text, j)
    if c in ")]":
        raise ValueError(f"unexpected '{c}'")
    if c == '"':
        j = i + 1
        while j < len(text) and text[j] != '"':
            j += 2 if text[j] == "\\" else 1
        if j >= len(text):
            raise ValueError("unterminated string")
        return j + 1
    if c == "|":
        j = i + 1
        while j < len(text) and text[j] != "|":
            j += 2 if text[j] == "\\" else 1
        if j >= len(text):
            raise ValueError("unterminated |symbol|")
        return j + 1
    if text.startswith("#\\", i):
        j = i + 3  # `#\` のあとの1文字は、区切りの文字でも文字の値である
        while j < len(text) and text[j] not in _DELIMITERS:
            j += 1
        return j
    j = i
    while j < len(text) and text[j] not in _DELIMITERS:
        j += 1
    if j == i:
        raise ValueError(f"unexpected character {c!r}")
    return j


def split_forms(text):
    """Split source text into the texts of its top-level data, dropping comments between them.

    行コメント、入れ子のブロックコメント(`#| |#`)、データコメント(`#;`)を読み飛ばす。
    文字列、`|...|` の記号、文字(`#\\(` など)の中の括弧は数えない。
    """
    forms, i = [], _skip_atmosphere(text, 0)
    while i < len(text):
        end = _datum_end(text, i)
        forms.append(text[i:end])
        i = _skip_atmosphere(text, end)
    return forms


_GROUP = re.compile(r'^\(test-(begin|end)(?=[\s)])')


def sections(forms):
    """Group the forms into the sections directly under the outermost `(test-begin ...)` group.

    節は、外側の群の直下にある `(test-begin "名前")` から、対応する `(test-end)` までの形式である
    (入れ子の群を含む)。外側の群の外の形式(import 宣言など)と、節の間の形式は含めない。
    """
    result, depth, current = [], 0, None
    for form in forms:
        m = _GROUP.match(form)
        kind = m.group(1) if m else None
        if depth == 1 and kind is None:
            # Why: 節の間の形式を黙って落とすと、節が頼る定義が欠ける。今のスイートには無い。
            raise ValueError(f"a form between sections is not supported: {form[:60]}")
        if kind == "begin":
            depth += 1
            if depth == 2:
                name = re.search(r'"((?:[^"\\]|\\.)*)"', form)
                current = Section(name.group(1) if name else f"section {len(result) + 1}", [])
                result.append(current)
        if current is not None and depth >= 2:
            current.forms.append(form)
        if kind == "end":
            if depth == 2:
                current = None
            depth -= 1
    return result


# 準拠テストのうち、datum ラベルの番号を 0 か 1 に決めて印字を比べるテストと、その置き換え。
# Why: R7RS 2.4 はラベルの番号を決めておらず、goal.md も番号を問わない。原本(SHA-256 で固定)は
# 変えずに、節を組むときに、印字を読み戻した値の形(共有と循環)と、読み終えたら入力が尽きることを
# 確かめるテストへ置き換える。読み戻すので、read が datum ラベルを読めることも前提にする。
# 名前 -> (原本の形式, 置き換える形式)。
LABEL_TESTS = {
    "write-cyclic": (
        """(test #t
    (and (member
          (let ((out (open-output-string))
                (x (list 1)))
            (set-cdr! x x)
            (write x out)
            (get-output-string out))
          ;; labels not guaranteed to be 0 indexed, spacing may differ
          '("#0=(1 . #0#)" "#1=(1 . #1#)"))
         #t))""",
        """(test #t
    (let ((out (open-output-string))
          (x (list 1)))
      (set-cdr! x x)
      (write x out)
      (let* ((in (open-input-string (get-output-string out)))
             (y (read in)))
        (and (pair? y) (eqv? (car y) 1) (eq? y (cdr y))
             (eof-object? (read in))))))""",
    ),
    "write-shared": (
        """(test #t
    (and (member (let ((out (open-output-string))
                       (x (list 1 2 3)))
                   (write-shared (list x x) out)
                   (get-output-string out))
                 '("(#0=(1 2 3) #0#)" "(#1=(1 2 3) #1#)"))
         #t))""",
        """(test #t
    (let ((out (open-output-string))
          (x (list 1 2 3)))
      (write-shared (list x x) out)
      (let* ((in (open-input-string (get-output-string out)))
             (y (read in)))
        (and (list? y) (= (length y) 2)
             (equal? (car y) '(1 2 3)) (eq? (car y) (cadr y))
             (eof-object? (read in))))))""",
    ),
}


def suite_sections(text):
    """Split the conformance suite into its sections, replacing the tests that fix the label numbers.

    置き換えるテストが原本にちょうど1つずつ無ければ、原本が想定と違うので止める。
    """
    forms = split_forms(text)
    for name, (old, new) in LABEL_TESTS.items():
        if forms.count(old) != 1:
            raise ValueError(f"the suite does not have exactly one form for {name}")
        forms[forms.index(old)] = new
    return sections(forms)


def section_program(section, prelude=True):
    """The program that runs one section: the standard imports, the test shim, the forms, a done marker."""
    # 準拠テストは (scheme r5rs) も読み込むので、標準の前置きの末尾の ")" の前に足す。
    imports = [PRELUDES["r7rs"][:-1] + " (scheme r5rs))"] if prelude else []
    return "\n".join([*imports, SHIM, *section.forms, "(kit-section-done)", ""])


def parse_section_output(stdout):
    """Count the `;;KIT` records a section program wrote, and whether it reached its end."""
    counts = {"pass": 0, "fail": 0, "error": 0, "done": False, "failures": []}
    # Why: テスト自身が改行なしで書いた出力のあとにも記録が続くので、行の途中も探す。
    for m in _RECORD.finditer(stdout):
        status, form = m.group(1), m.group(2) or ""
        if status == "done":
            counts["done"] = True
        else:
            counts[status] += 1
            if status != "pass":
                counts["failures"].append(f"{status} {form}".rstrip())
    return counts


_RECORD = re.compile(r";;KIT (pass|fail|error|done)\b ?([^\n]*)")


def section_result(run):
    """Judge one section: pass only if it ran to the end with no failed test and no error."""
    counts = parse_section_output(run.stdout)
    if run.runner_error:
        status = "runner_error"
    elif run.timed_out:
        status = "timeout"
    elif run.truncated:
        status = "overflow"
    elif run.memory:
        status = "memory"
    elif not counts["done"] or run.exit != 0:
        status = "incomplete"
    elif counts["fail"] or counts["error"]:
        status = "fail"
    elif run.stderr.strip():
        # Why: 捕まえられない誤りのあとも終了コード 0 で続く実装では、誤りの起きた形式の中の
        # テストが記録されないまま、節が最後まで走る。標準エラーの出力でそれを見つける。
        status = "stderr"
    elif counts["pass"] == 0:
        status = "empty"
    else:
        status = "pass"
    return {"status": status, "pass": counts["pass"], "fail": counts["fail"], "error": counts["error"],
            "failures": counts["failures"][:FAILURES_KEPT], "exit": run.exit, "stderr": run.stderr[-600:]}


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ---------------------------------------------------------------- ここから下は入出力を伴う

def _status_kb(status, key):
    m = re.search(rf"^{re.escape(key)}:\s+(\d+) kB", status, re.MULTILINE)
    return int(m.group(1)) if m else None


def _group_rss_kb(pgid):
    """The total VmRSS in KiB of the processes in the process group `pgid` (Linux /proc)."""
    total = 0
    for stat in Path("/proc").glob("[0-9]*/stat"):
        try:
            fields = stat.read_text().rsplit(")", 1)[1].split()
            if int(fields[2]) != pgid:  # state ppid pgrp ...
                continue
            total += _status_kb((stat.parent / "status").read_text(), "VmRSS") or 0
        except (OSError, IndexError, ValueError):
            continue
    return total


READ_GRACE = 2  # 制限時間で止めた後、残りの出力を読み切るまで待つ秒数


def _kill(proc):
    try:
        os.killpg(proc.pid, 9)
    except (ProcessLookupError, PermissionError):
        pass


def execute(cmd, program, timeout=DEFAULT_TIMEOUT, limit=OUTPUT_LIMIT, memory_limit=MEMORY_LIMIT):
    """Run `cmd prog.scm` in a fresh directory under the C.UTF-8 locale and collect the result.

    標準出力が上限を超えたら止める(終わらない出力のため)。標準エラーは上限を超えた分を読み捨てる。
    """
    with tempfile.TemporaryDirectory(prefix="acceptance-") as tmp:
        path = Path(tmp) / "prog.scm"
        path.write_text(program, encoding="utf-8")
        for name, text in (INCLUDED_FILE, INCLUDED_CI_FILE):
            (Path(tmp) / name).write_text(text, encoding="utf-8")
        env = {**os.environ, "LC_ALL": "C.UTF-8"}
        t0 = time.monotonic()
        try:
            proc = subprocess.Popen([*cmd, str(path)], cwd=tmp, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    start_new_session=True, env=env)
        except OSError as e:
            return Run(stdout="", stderr="", exit=None, timed_out=False, runner_error=str(e))
        bufs, truncated, stuck = {"out": bytearray(), "err": bytearray()}, threading.Event(), threading.Event()
        # Why: 別のセッションに移った子孫(setsid)はプロセスグループの外にいて止められず、出力を
        # 開いたままだと読み終わらない。読み取りは1本のスレッドで、期限つきの非ブロッキングで行い、
        # 期限が来たら読み取りをやめてパイプを閉じる(スレッドもパイプも残さない)。期限は、
        # 制限時間で止めた後に残りの出力を読み切る分だけ、制限時間より少し後にする。
        reader_deadline = t0 + timeout + READ_GRACE

        def collect():
            streams = {proc.stdout.fileno(): "out", proc.stderr.fileno(): "err"}
            with selectors.DefaultSelector() as sel:
                for fd, key in streams.items():
                    os.set_blocking(fd, False)
                    sel.register(fd, selectors.EVENT_READ, key)
                try:
                    while sel.get_map():
                        remaining = reader_deadline - time.monotonic()
                        if remaining <= 0:
                            stuck.set()
                            return
                        for sk, _ in sel.select(min(remaining, 0.1)):
                            try:
                                chunk = os.read(sk.fd, 65536)
                            except BlockingIOError:
                                continue
                            if not chunk:
                                sel.unregister(sk.fd)
                                continue
                            key = sk.data
                            room = limit - len(bufs[key])
                            bufs[key] += chunk[:max(room, 0)]
                            if len(chunk) > room and key == "out":
                                truncated.set()
                                _kill(proc)
                                sel.unregister(sk.fd)
                finally:
                    proc.stdout.close()
                    proc.stderr.close()

        reader = threading.Thread(target=collect, daemon=True)
        reader.start()
        timed_out, over_memory, done = threading.Event(), threading.Event(), threading.Event()

        def watch_memory():
            # Why: 子プロセスがメモリを使い果たすと、測る側まで OOM キラーの対象になる。
            # 実行のコマンドが包み(シェルのスクリプトなど)でもよいよう、プロセスグループ全体を数える。
            if not Path("/proc/self/status").exists():
                return
            while not done.wait(0.1):
                rss = _group_rss_kb(proc.pid)
                if rss * 1024 > memory_limit:
                    over_memory.set()
                    _kill(proc)
                    return

        def on_timeout():
            timed_out.set()
            _kill(proc)

        timer = threading.Timer(timeout, on_timeout)
        timer.daemon = True
        timer.start()
        watcher = threading.Thread(target=watch_memory, daemon=True)
        watcher.start()
        proc.wait()
        seconds = time.monotonic() - t0
        timer.cancel()
        done.set()
        watcher.join()
        # Why: プログラムが残した子孫のプロセスが標準出力を開いたままだと、読み終わらない。
        # プログラムが終わったら、プロセスグループごと止める。
        _kill(proc)
        reader.join()
        if stuck.is_set():
            timed_out.set()
        out, err = bytes(bufs["out"]), bytes(bufs["err"])
        return Run(stdout=out.decode("utf-8", "replace"), stderr=err.decode("utf-8", "replace"),
                   exit=None if timed_out.is_set() else proc.returncode, timed_out=timed_out.is_set(),
                   truncated=truncated.is_set(), seconds=round(seconds, 3), memory=over_memory.is_set())


def fix_stack_limit():
    """Pin RLIMIT_STACK for the children so that deep-recursion results do not depend on the caller."""
    soft, hard = resource.getrlimit(resource.RLIMIT_STACK)
    if hard == resource.RLIM_INFINITY or hard >= STACK_LIMIT:
        resource.setrlimit(resource.RLIMIT_STACK, (STACK_LIMIT, hard))
        return STACK_LIMIT
    return soft


def load_programs(directory):
    directory = Path(directory)
    return [parse_probe(p.read_text(encoding="utf-8"), str(p.relative_to(directory).with_suffix("")))
            for p in sorted(directory.rglob("*.scm"))]


def load_identifiers(directory):
    """{library name: [identifier, ...]} from the identifiers/*.txt lists."""
    return {p.stem: [line.strip() for line in p.read_text(encoding="utf-8").splitlines()
                     if line.strip() and not line.startswith(";")]
            for p in sorted(Path(directory).glob("*.txt"))}


def _clip(text, n=600):
    return text if len(text) <= n else text[:n] + f"...[{len(text) - n} more chars]"


def run_probes(cmd, directory, timeout, prelude=True):
    probes = load_programs(directory)

    def one(probe):
        run = execute(cmd, build_program(probe.body, probe.prelude, prelude), timeout)
        return probe, {"status": judge(probe, run), "title": probe.title, "exit": run.exit,
                       "stdout": _clip(run.stdout), "stderr": _clip(run.stderr)}

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = {p.id: r for p, r in pool.map(one, probes)}
    checks = [p for p in probes if p.kind == "check"]
    passed = sum(results[p.id]["status"] == "pass" for p in checks)
    return results, {"pass": passed, "total": len(checks), "met": bool(checks) and passed == len(checks)}


def run_identifiers(cmd, directory, timeout, prelude=True):
    libraries = load_identifiers(directory)
    jobs = [(lib, name) for lib, names in libraries.items() for name in names]

    def one(job):
        lib, name = job
        body, _ = identifier_program(name)
        program = f"{identifier_imports(lib, name, body, libraries)}\n{body}" if prelude else body
        run = execute(cmd, program, timeout)
        return lib, name, judge_identifier(name, run)

    results = {lib: {} for lib in libraries}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for lib, name, status in pool.map(one, jobs):
            results[lib][name] = status
    passed = sum(s == "pass" for names in results.values() for s in names.values())
    return results, {"pass": passed, "total": len(jobs), "met": bool(jobs) and passed == len(jobs)}


def run_r7rs(cmd, suite, timeout, prelude=True):
    if sha256_file(suite) != SUITE_SHA256:
        raise SystemExit(f"{suite}: the SHA-256 differs from the recorded one; restore the file from vendor/README.md")
    secs = suite_sections(Path(suite).read_text(encoding="utf-8"))

    def one(section):
        return section.name, section_result(execute(cmd, section_program(section, prelude), timeout))

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = dict(pool.map(one, secs))
    ok = sum(r["status"] == "pass" for r in results.values())
    tests = sum(r["pass"] for r in results.values())
    return results, {"sections_pass": ok, "sections": len(secs), "tests_pass": tests,
                     "met": bool(secs) and ok == len(secs)}


def run_bench(cmd, directory, repeat, timeout, prelude=True):
    results = {}
    for bench in load_programs(directory):
        program, times, status = build_program(bench.body, bench.prelude, prelude), [], "pass"
        for _ in range(repeat):
            run = execute(cmd, program, timeout)
            status = judge(bench, run)
            if status != "pass":
                break
            times.append(run.seconds)
        results[bench.id] = {"status": status, "median_seconds": statistics.median(times) if status == "pass" else None,
                             "runs": times}
    ok = sum(r["status"] == "pass" for r in results.values())
    return results, {"pass": ok, "total": len(results), "met": bool(results) and ok == len(results)}


def _print_summary(summary, out=sys.stdout):
    for suite, s in summary.items():
        mark = "MET" if s["met"] else "NOT MET"
        detail = ", ".join(f"{k}={v}" for k, v in s.items() if k != "met")
        out.write(f"{suite:12} {mark:8} {detail}\n")


def _positive_int(text):
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError(f"must be at least 1: {text}")
    return value


def resolve_command(cmd, cwd=None):
    """Makes the relative paths in the command absolute.

    プログラムは一時ディレクトリを作業ディレクトリにして走らせるので、`./sucheme` や
    `<インタプリタ> build/main` のような相対パスは、そのままでは見つからない。いまの作業ディレクトリ
    から見て存在する、絶対でないパスの引数だけを絶対パスに直す。パスと読むのは、`/` を含む語、`.`、
    `..` と、ふつうのファイルの名前である。`/` を含まないフォルダの名前(`python3 -m sucheme` の
    `sucheme`)はパスと読まない(パスとして渡すフォルダは `./lib` のように書く)。存在しないものとオプションはそのまま渡す(PATH から探すコマンドの名前も、ここでは
    変わらない)。
    """
    base = Path(cwd) if cwd is not None else Path.cwd()
    resolved = []
    for arg in cmd:
        path = Path(arg)
        target = base / path
        if not arg.startswith("-") and not path.is_absolute() and (
                target.is_file() or (("/" in arg or arg in (".", "..")) and target.exists())):
            resolved.append(str(target.resolve()))
        else:
            resolved.append(arg)
    return resolved


FAILURES_KEPT = 50  # section_result が節ごとに残す失敗の名前の数


def regressions(baseline, detail):
    """Returns what passed in the baseline and does not pass now.

    目標を満たすまでの CI の判定に使う(後退の検出)。プローブと識別子は項目ごとに、準拠テストは
    節ごとに、節の合格と合格の件数だけで比べる。失敗したテストの名前は比べない(名前は実装自身の
    write と fail/error の語で決まり、後退していなくても変わるため)。前置きの有無が違う記録とも
    同じ規則で比べる(import 宣言に対応する PR が、前置きなしで取った基準値と比べるため)。
    次は比べられないことを報告する(黙って通さない): 前の記録にない SUITE、読めない SUITE、
    合格が1件もない記録。
    """
    found = []
    guarded = 0
    for suite in ("probes", "identifiers", "r7rs"):
        if suite not in detail:
            continue
        if suite not in baseline:
            found.append(f"{suite}: no baseline for this suite")
            continue
        before, now = baseline[suite], detail[suite]
        if not isinstance(before, dict):
            found.append(f"{suite}: the baseline for this suite is not readable")
            continue
        if suite == "probes":
            for name, item in before.items():
                if item.get("status") == "pass":
                    guarded += 1
                    current = now.get(name, {}).get("status", "missing")
                    if current != "pass":
                        found.append(f"probes/{name}: {current}")
        elif suite == "identifiers":
            for lib, names in before.items():
                for name, status in names.items():
                    if status == "pass":
                        guarded += 1
                        current = now.get(lib, {}).get(name, "missing")
                        if current != "pass":
                            found.append(f"identifiers/{lib}/{name}: {current}")
        else:
            for section, item in before.items():
                passed = item.get("pass", 0)
                guarded += passed
                current = now.get(section) or {}
                if item.get("status") == "pass" and current.get("status") != "pass":
                    found.append(f"r7rs/{section}: pass -> {current.get('status', 'missing')}")
                elif current.get("pass", 0) < passed:
                    found.append(f"r7rs/{section}: {passed} -> {current.get('pass', 0)} tests pass")
    if guarded == 0 and not found:
        found.append("baseline: nothing passed in the baseline, so nothing is guarded")
    return found


def _load_baseline(ap, args):
    """Reads the baseline before running, so a bad path fails fast."""
    if not args.baseline:
        return None
    if args.suite == "bench":
        ap.error("--baseline does not apply to bench")
    if args.json and Path(args.json).resolve() == Path(args.baseline).resolve():
        ap.error("--json and --baseline must be different files")
    try:
        data = json.loads(Path(args.baseline).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        ap.error(f"cannot read --baseline: {e}")
    if not isinstance(data, dict):
        ap.error("--baseline is not a result file of this script")
    return data


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cmd", required=True, help='command that runs one program file, e.g. "./sucheme"')
    ap.add_argument("--json", help="write the detailed results here")
    ap.add_argument("--timeout", type=float, help="seconds per program (default: 60, r7rs 120, bench 300)")
    ap.add_argument("--no-prelude", action="store_true",
                    help="do not prepend the import declaration (progress only; never meets the criteria)")
    ap.add_argument("--baseline", help="exit by regressions against this earlier --json file instead of the criteria")
    sub = ap.add_subparsers(dest="suite", required=True)
    p = sub.add_parser("probes")
    p.add_argument("--dir", default=str(HERE / "probes"))
    sub.add_parser("identifiers")
    sub.add_parser("r7rs")
    b = sub.add_parser("bench")
    b.add_argument("--dir", default=str(HERE / "bench"))
    b.add_argument("--repeat", type=_positive_int, default=5)
    sub.add_parser("all")
    args = ap.parse_args(argv)
    baseline = _load_baseline(ap, args)
    cmd = resolve_command(shlex.split(args.cmd))
    fix_stack_limit()
    prelude = not args.no_prelude

    def timeout(suite):
        return args.timeout if args.timeout is not None else SUITE_TIMEOUTS[suite]

    detail, summary = {}, {}
    if args.suite in ("probes", "all"):
        directory = args.dir if args.suite == "probes" else HERE / "probes"
        detail["probes"], summary["probes"] = run_probes(cmd, directory, timeout("probes"), prelude)
    if args.suite in ("identifiers", "all"):
        detail["identifiers"], summary["identifiers"] = run_identifiers(cmd, HERE / "identifiers",
                                                                        timeout("identifiers"), prelude)
    if args.suite in ("r7rs", "all"):
        detail["r7rs"], summary["r7rs"] = run_r7rs(cmd, HERE / "vendor" / "r7rs-tests.scm",
                                                   timeout("r7rs"), prelude)
    if args.suite == "bench":
        detail["bench"], summary["bench"] = run_bench(cmd, args.dir, args.repeat, timeout("bench"), prelude)
    if not prelude:
        # Why: import 宣言を省いた結果は途中の進み具合で、CLI の約束どおりの実行ではない。
        for s in summary.values():
            s["met"] = False
    _print_summary(summary)
    if args.json:
        data = {**detail, "summary": summary, "no_prelude": not prelude}
        Path(args.json).write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    if args.baseline:
        found = regressions(baseline, detail)
        for line in found:
            print(f"regression  {line}")
        print(f"baseline  {'NO REGRESSION' if not found else f'{len(found)} REGRESSION(S)'}")
        return 1 if found else 0
    return 0 if all(s["met"] for s in summary.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
