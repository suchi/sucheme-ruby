"""Tests for check_manual.py.

処理系の代わりに、決まった書き方にだけ決まった出力を返す偽のスクリプト(FAKE)を使う。
Scheme を解釈するのではなく、行の中の決まった形を左から順に拾って振る舞う。検査の判定
(例の積み上げ、誤りの行の直し方、検査を外れる書き方の断り方)だけを確かめるためである。
"""

import os
import stat
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_manual

FAKE = r'''
import os, re, sys, time, random
path = sys.argv[1]
args = sys.argv[1:]
text = open(path, encoding="utf-8").read()
out = sys.stdout
token = re.compile(r'\(display "([^"]*)"\)|\(newline\)|\(car \'\(\)\)|\(exit (\d+)\)|\(read-line\)'
                   r'|\(command-line\)|\(read-file "([^"]*)"\)|\(write-file "([^"]*)" "([^"]*)"\)'
                   r'|\(sleep\)|\(random\)|\(import [^)]*\)+|\(define [^)]*\)+'
                   r'|\(once "([^"]*)"\)|\(spawn "([^"]*)"\)|\(warn "([^"]*)"\)')
seen_other = False
for lineno, line in enumerate(text.split("\n"), 1):
    line = line.split(";", 1)[0]
    for m in token.finditer(line):
        s = m.group(0)
        col = m.start() + 1
        if s.startswith("(import"):
            if "(bad)" in s:
                sys.stderr.write(f"error: {path}:{lineno}:{col}: unknown library (bad)\n")
                sys.exit(1)
            if seen_other:
                out.flush()
                sys.stderr.write(f"error: {path}:{lineno}:{col}: import after a form\n")
                sys.exit(1)
            continue
        seen_other = True
        if m.group(1) is not None:
            out.write(m.group(1))
        elif s == "(newline)":
            out.write("\n")
        elif s.startswith("(car"):
            out.flush()
            sys.stderr.write(f"error: {path}:{lineno}:{col}: car: expected a pair\n")
            sys.exit(1)
        elif m.group(2) is not None:
            out.flush()
            sys.exit(int(m.group(2)))
        elif s == "(read-line)":
            out.write(sys.stdin.readline().rstrip("\n") + "\n")
        elif s == "(command-line)":
            out.write(" ".join(args) + "\n")
        elif m.group(3) is not None:
            out.write(open(m.group(3), encoding="utf-8").read())
        elif m.group(4) is not None:
            open(m.group(4), "w", encoding="utf-8").write(m.group(5))
        elif s == "(sleep)":
            out.flush()
            time.sleep(60)
        elif s == "(random)":
            out.write(str(random.random()) + "\n")
        elif m.group(6) is not None:
            # 1回目だけ書く(2回目からは何も書かずに正常に終わる)
            if not os.path.exists(m.group(6)):
                open(m.group(6), "w").close()
                out.write("first\n")
        elif m.group(8) is not None:
            out.flush()
            sys.stderr.write(m.group(8) + "\n")
            sys.stderr.flush()
        elif m.group(7) is not None:
            # 標準出力を閉じた子を残して終わる。子は少し後にファイルを作る
            out.flush()
            if os.fork() == 0:
                os.close(0); os.close(1); os.close(2)
                time.sleep(0.5)
                open(m.group(7), "w").close()
                os._exit(0)
out.flush()
'''

IDENTIFIERS = {"foo": "; a comment\ncar\ncdr\n"}


def write_tree(root: Path, files: dict):
    for name, text in files.items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(text).lstrip("\n"), encoding="utf-8")


BASE = {
    "README.md": """
        # Manual

        [tutorial](tutorial/README.md) [guide](guide/README.md)
        [reference](reference/README.md) [programs](programs/README.md)
        """,
    "tutorial/README.md": "# Tutorial\n",
    "guide/README.md": "# Guide\n",
    "reference/README.md": "# Reference\n\n[foo](scheme-foo.md)\n",
    "reference/scheme-foo.md": """
        # (scheme foo)

        | identifier | section |
        | --- | --- |
        | `car` | 6.4 |
        | `cdr` | 6.4 |
        """,
    "programs/README.md": "# Programs\n",
}


class CheckerTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        fake = self.tmp / "fake.py"
        fake.write_text(FAKE, encoding="utf-8")
        self.cmd = f"{sys.executable} {fake}"
        self.ids = self.tmp / "identifiers"
        write_tree(self.ids, {f"{k}.txt": v for k, v in IDENTIFIERS.items()})
        self.root = self.tmp / "manual"
        write_tree(self.root, BASE)

    def tearDown(self):
        self._tmp.cleanup()

    def add(self, files: dict):
        write_tree(self.root, files)

    def page(self, body: str, name="tutorial/01.md"):
        """Adds a page linked from the tutorial README and returns its problems."""
        self.add({name: body, "tutorial/README.md": f"# Tutorial\n\n[c]({Path(name).name})\n"})
        return self.check(only_page=name)

    def check(self, only_page=None, **kw):
        options = {"cmd": self.cmd, "identifiers": self.ids, "timeout": 5}
        options.update(kw)
        root = options.pop("root", self.root)
        problems = check_manual.check(root, **options)
        if only_page:
            problems = [p for p in problems if p.startswith(only_page)]
        return problems

    def assertClean(self, problems):
        self.assertEqual(problems, [])

    def assertProblem(self, problems, *fragments):
        self.assertTrue(any(all(f in p for f in fragments) for p in problems),
                        f"no problem with {fragments} in {problems}")


class SchemeBlockTest(CheckerTestCase):
    def test_a_block_and_its_output_pass(self):
        self.assertClean(self.page('''
            ```scheme
            (display "hi")
            (newline)
            ```

            ```output
            hi
            ```
            '''))

    def test_a_block_without_output_must_print_nothing(self):
        problems = self.page('''
            ```scheme
            (display "hi")
            ```
            ''')
        self.assertProblem(problems, "tutorial/01.md:1:", "hi")

    def test_a_wrong_output_is_reported_at_the_block(self):
        problems = self.page('''
            text

            ```scheme
            (display "hi")
            ```

            ```output
            ho
            ```
            ''')
        self.assertProblem(problems, "tutorial/01.md:3:", "ho", "hi")

    def test_blocks_build_on_each_other_and_show_only_their_own_output(self):
        self.assertClean(self.page('''
            ```scheme
            (display "a")
            ```

            ```output
            a
            ```

            ```scheme
            (display "b")
            ```

            ```output
            b
            ```
            '''))

    def test_output_that_changes_between_runs_is_reported(self):
        problems = self.page('''
            ```scheme
            (random)
            ```

            ```output
            x
            ```

            ```scheme
            (display "b")
            ```
            ''')
        self.assertProblem(problems, "tutorial/01.md:9:", "earlier blocks")

    def test_an_error_is_shown_at_its_line_in_the_block_with_the_exit_code(self):
        self.assertClean(self.page('''
            ```scheme
            (display "x")
            (display "y") (car '())
            ```

            ```output
            xy
            error: 2:15: car: expected a pair
            [exit 1]
            ```
            '''))

    def test_a_block_that_fails_is_not_carried_to_the_next(self):
        self.assertClean(self.page('''
            ```scheme
            (car '())
            ```

            ```output
            error: 1:1: car: expected a pair
            [exit 1]
            ```

            ```scheme
            (display "after")
            ```

            ```output
            after
            ```
            '''))

    def test_exit_is_shown_as_its_code(self):
        self.assertClean(self.page('''
            ```scheme
            (display "bye")
            (exit 3)
            ```

            ```output
            bye
            [exit 3]
            ```
            '''))

    def test_a_block_that_calls_exit_is_not_carried_to_the_next(self):
        # Why: 終了コード 0 でも、exit の後ろに積んだブロックの式には実行が届かない。
        problems = self.page('''
            ```scheme
            (display "bye")
            (newline)
            (exit 0)
            ```

            ```output
            bye
            ```

            ```scheme
            (car '())
            ```
            ''')
        self.assertProblem(problems, "tutorial/01.md:11:", "car: expected a pair")

    def test_the_stderr_of_earlier_blocks_is_not_repeated(self):
        self.assertClean(self.page('''
            ```scheme
            (warn "careful")
            ```

            ```output
            careful
            ```

            ```scheme
            (display "b")
            ```

            ```output
            b
            ```

            ```scheme
            (car '())
            ```

            ```output
            error: 1:1: car: expected a pair
            [exit 1]
            ```
            '''))

    def test_an_early_failure_after_earlier_stderr_is_not_a_change(self):
        self.assertClean(self.page('''
            ```scheme
            (warn "w")
            ```

            ```output
            w
            ```

            ```scheme
            (import (bad))
            ```

            ```output
            error: 1:1: unknown library (bad)
            [exit 1]
            ```
            '''))

    def test_the_common_head_of_stderr_is_taken_by_lines(self):
        self.assertEqual(check_manual._delta("error-count: 3\n", "error: prog.scm:1:9: bad\n", True, loose=True),
                         "error: prog.scm:1:9: bad\n")
        self.assertEqual(check_manual._delta("a\nb\n", "a\nerror: x\n", True, loose=True), "error: x\n")
        self.assertIsNone(check_manual._delta("a\n", "b\n", False, loose=True))

    def test_which_blocks_call_exit(self):
        def calls(text):
            return check_manual.calls_exit(check_manual.Block("scheme", [], text.split("\n"), 1))
        for text in ["(exit 0)", "(exit)", "(emergency-exit 1)", "(if x (exit 2))", "(|exit| 0)",
                     "(define (quit) (exit 0))", "#;x(exit 0)", "#;#;a b (exit 0)", "#;,@(x) (exit 0)",
                     "#;#t(exit 0)", "#;#e1(exit 0)", "#;#u8(1)(exit 0)"]:
            with self.subTest(text=text):
                self.assertTrue(calls(text))
        for text in ['(display "(exit 0)")', "; (exit 0)", "#| (exit 0) |#", "#;(exit 0)", "#; (exit 0)",
                     "(my-exit 0)", "(exit-code)", "(display #\\x)", "#;'(exit 0)", "#;`(exit 0)",
                     "#;,@(exit 0)", "#; ; c\n(exit 0)", "#;#|c|#(exit 0)", "(a #;)", "(define |exit x| 1)",
                     "#;#(exit 0)", "#;#u8(1 (exit 0))"]:
            with self.subTest(text=text):
                self.assertFalse(calls(text))

    def test_exit_in_strings_and_comments_does_not_stop_the_carrying(self):
        self.assertClean(self.page('''
            ```scheme
            (define x 1) ; (exit 0) in a comment
            (display "exit")
            ```

            ```output
            exit
            ```

            ```scheme
            (display "next")
            ```

            ```output
            next
            ```
            '''))

    def test_a_shorter_output_from_a_successful_run_is_a_change(self):
        flag = self.tmp / "flag"
        problems = self.page(f'''
            ```scheme
            (once "{flag}")
            ```

            ```output
            first
            ```

            ```scheme
            (display "")
            ```
            ''')
        self.assertProblem(problems, "tutorial/01.md:9:", "earlier blocks")

    def test_a_quoted_import_is_not_a_declaration(self):
        for text in ["(display 1) '(import (x))", "`(import (x))", "#(import x)", ",(import (x))", ",@(import (x))"]:
            with self.subTest(text=text):
                self.assertEqual(check_manual.split_imports(text), (text, []))

    def test_imports_are_moved_to_the_front_of_the_program(self):
        self.assertClean(self.page('''
            ```scheme
            (import (scheme base))
            (display "a")
            ```

            ```output
            a
            ```

            ```scheme
            (import (scheme write))
            (display "b") (car '())
            ```

            ```output
            b
            error: 2:15: car: expected a pair
            [exit 1]
            ```
            '''))

    def test_a_moved_import_keeps_its_line_and_column_in_the_block(self):
        self.assertClean(self.page('''
            ```scheme
            (display "a")
            ```

            ```output
            a
            ```

            ```scheme
            (display "b")
               (import (bad))
            ```

            ```output
            error: 2:4: unknown library (bad)
            [exit 1]
            ```
            '''))

    def test_an_import_commented_out_by_a_datum_comment_stays_in_place(self):
        program, _ = check_manual.build_program([check_manual.Block("scheme", [], ['(display "a") #; (import (bad))'], 1)])
        self.assertEqual(program, '(display "a") #; (import (bad))\n')

    def test_imports_in_strings_characters_and_comments_are_not_forms(self):
        text = '"(import (a))" #\\( ; (import (b))\n#| (import (c)) |# (import (d))\n#;(x) (import (e))'
        _, imports = check_manual.split_imports(text)
        self.assertEqual([form for _, _, form in imports], ["(import (d))", "(import (e))"])

    def test_fresh_starts_a_new_session(self):
        self.assertClean(self.page('''
            ```scheme
            (display "a")
            ```

            ```output
            a
            ```

            ```scheme fresh
            (import (scheme write))
            (display "b")
            ```

            ```output
            b
            ```
            '''))

    def test_fresh_does_not_run_the_earlier_blocks_again(self):
        problems = self.page('''
            ```scheme
            (random)
            ```

            ```output
            x
            ```

            ```scheme fresh
            (display "b")
            ```

            ```output
            b
            ```
            ''')
        self.assertProblem(problems, "tutorial/01.md:1:")
        self.assertFalse([p for p in problems if p.startswith("tutorial/01.md:9:")], problems)

    def test_a_block_that_does_not_finish_is_reported(self):
        problems = self.page('''
            ```scheme
            (sleep)
            ```
            ''')
        self.assertProblem(problems, "tutorial/01.md:1:", "timed out")


class FenceRuleTest(CheckerTestCase):
    def rejected(self, body, *fragments):
        self.assertProblem(self.page(body), *fragments)

    def test_a_fence_without_an_info_string(self):
        self.rejected("```\n(display \"x\")\n```\n", "tutorial/01.md:1:", "info string")

    def test_an_unknown_info_string(self):
        self.rejected("```lisp\n(display \"x\")\n```\n", "tutorial/01.md:1:", "lisp")

    def test_an_indented_fence(self):
        self.rejected("text\n\n  ```scheme\n  (display \"x\")\n  ```\n", "tutorial/01.md:3:", "indented")

    def test_a_fence_in_a_list(self):
        self.rejected("- ```scheme\n(display \"x\")\n```\n", "tutorial/01.md:1:", "list")

    def test_a_fence_in_a_quote(self):
        self.rejected("> ```scheme\n> (display \"x\")\n> ```\n", "tutorial/01.md:1:", "quote")

    def test_a_tilde_fence(self):
        self.rejected("~~~scheme\n(display \"x\")\n~~~\n", "tutorial/01.md:1:", "~~~")

    def test_an_unclosed_fence(self):
        self.rejected("text\n\n```scheme\n(display \"x\")\n", "tutorial/01.md:3:", "not closed")

    def test_a_line_that_can_become_an_indented_code_block(self):
        self.rejected("text\n\n    (display \"x\")\n", "tutorial/01.md:3:", "indented")

    def test_a_line_starting_with_a_tab(self):
        self.rejected("text\n\n\t(display \"x\")\n", "tutorial/01.md:3:", "indented")

    def test_lines_indented_by_tabs_and_spaces_together(self):
        for n, line in enumerate(["\t\t(car 1)", "  \t(car 2)", "    \t(car 3)"]):
            with self.subTest(line=line):
                self.rejected(f"text\n\n{line}\n", "tutorial/01.md:3:", "indented")

    def test_indented_code_inside_a_list_item_or_after_a_break(self):
        cases = [
            "-     (car 1)\n",
            "-\t\t(car 2)\n",
            "1.     (car 3)\n",
            "text\n\n- - -\n\n    (car 4)\n",
            "text\n\n* * *\n\n    (car 5)\n",
            "- a\n\n> q\n\n    (car 6)\n",
            "text\n1990. was a year\n\n      (car 7)\n",
            "> -     (car 8)\n",
            "- a\n  - b\n```text\nx\n```\n    (car 9)\n",
        ]
        for body in cases:
            with self.subTest(body=body):
                self.assertProblem(self.page(body), "indented")

    def test_lines_that_are_not_indented_code_pass(self):
        cases = [
            ">\t(car 1)\n",
            "10. a\n       more text\n",
            "> > text\n",
            "1. a\n2. b\n   - c\n",
            "text\n\n2. item\n      more text\n",
            "- a\n\n  > q\n\n  more text\n",
            "text\n```text\nx\n```\n2. item\n      more text\n",
            "- a\n2. b\n      more text\n",
            "10. step\n\n    > quoted\n",
            "text\n---\n",
        ]
        for body in cases:
            with self.subTest(body=body):
                self.assertClean(self.page(body))

    def test_strict_forms_around_lists_quotes_and_breaks(self):
        cases = [
            ("text\n-\n    (car 1)\n", "indented"),
            ("-\n\n     (car 1)\n", "empty list item"),
            ("- a\n\n    - - -\n\n        (car 1)\n", "indented thematic break"),
            ("10. step\n\n    >     (car 1)\n", "indented"),
            ("- a\n  - b\n    >     (car 1)\n", "indented"),
            ("Some text <!-- a note that is not closed\n\n```scheme\n(car '())\n```\n", "comment"),
            ("`x` <!-- y\n\n```lisp\nx\n```\n", "comment"),
            ("text\n- \n    (car 1)\n", "indented"),
            ("- -\nb\n2. x\n\n      (car 1)\n", "empty list item"),
            ("- >     (car 1)\n", "indented"),
            ("- > -     (car 1)\n", "indented"),
            ("- - > -     (car 1)\n", "indented"),
            ("> - -     (car 1)\n", "indented"),
            ("> 1. -     (car 1)\n", "indented"),
            ("- > - >     (car 1)\n", "indented"),
            ("- *\n", "empty list item"),
            ("- 1.\n", "empty list item"),
            ("- - \n", "empty list item"),
            ("- -     \n", "empty list item"),
            ("-  \n      (car 1)\n", "empty list item"),
            ("-\t\n      (car 1)\n", "empty list item"),
            ("1.  \n       (car 1)\n", "empty list item"),
            ("text\n\n ***\n", "indented thematic break"),
            ("text\n\n>>     (car 1)\n", "indented"),
        ]
        for body, fragment in cases:
            with self.subTest(body=body):
                self.assertProblem(self.page(body), fragment)

    def test_html_comments_follow_the_block_rules(self):
        # 行頭の注釈は、閉じる行の全体を隠す。行の途中の、同じ行で閉じる注釈は、その部分だけを隠す。
        self.add({"guide/p.md": "# P\n", "guide/q.md": "# Q\n",
                  "guide/README.md": "# Guide\n\n<!-- x --> [p](p.md)\n\ntext <!-- y --> [q](q.md)\n"})
        problems = self.check()
        self.assertProblem(problems, "guide/p.md", "reachable")
        self.assertFalse([p for p in problems if "guide/q.md" in p], problems)
        self.assertProblem(self.page("<!--\nhidden\n-->\n[l](after.md)\n"), "after.md")
        problems = self.page("text <!-- c --> [l](nowhere.md)\n<!-- a -->\n```lisp\nx\n```\n")
        self.assertProblem(problems, "nowhere.md")
        self.assertProblem(problems, "lisp")

    def test_an_html_comment_block_closes_the_open_lists(self):
        # Why: 行頭の注釈は HTML のブロックで、字下げが項目の中身の桁に届かなければ、リストを閉じる。
        self.assertProblem(self.page("- a\n\n<!-- c -->\n    (car 1)\n"), "indented")
        self.assertProblem(self.page("- a\n<!--\nc\n-->\n\n    (car 1)\n"), "indented")

    def test_an_html_comment_block_inside_a_deep_list_item(self):
        self.assertClean(self.page("- a\n  - b\n\n    <!--\n    hidden\n    -->\n"))

    def test_a_comment_block_indented_by_four_is_not_a_comment(self):
        problems = self.page("text\n\n    <!--\n```lisp\nx\n```\n")
        self.assertProblem(problems, "indented")
        self.assertProblem(problems, "lisp")

    def test_inline_code_does_not_keep_an_html_comment_block_open(self):
        # Why: HTML のブロックの中ではインラインのコードを読まないので、`-->` を含む行でブロックは閉じる。
        self.assertProblem(self.page("<!--\nNote `-->` arrow\n```lisp\nx\n```\n-->\n"), "lisp")

    def test_an_opener_that_is_also_a_closer_closes_on_its_line(self):
        # Why: `<!-->` を同じ行で閉じると読むかは実装で分かれる。閉じると読み、後ろを検査する側に倒す。
        self.assertProblem(self.page("<!-->\n```lisp\nx\n```\n"), "lisp")

    def test_html_after_the_end_of_a_comment_block_is_checked_for_code(self):
        self.assertProblem(self.page("<!-- x --> shown <pre>(car 1)</pre>\n"), "<pre>")

    def test_two_comments_on_a_line_keep_the_link_between(self):
        self.assertProblem(self.page("text <!-- a --> [l](mid.md) <!-- b -->\n"), "mid.md")

    def test_a_comment_block_in_a_list_item_must_close_inside_the_item(self):
        # Why: 項目の中身の桁に届かない行で、項目と HTML のブロックが終わる。後ろは表示されうるので断る。
        problems = self.page("- step\n\n  <!--\nnote\n```lisp\nx\n```\n  -->\n")
        self.assertProblem(problems, "tutorial/01.md:4:", "comment")
        self.assertProblem(problems, "lisp")
        self.assertProblem(self.page("- step\n\n  <!--\nnote\n    (car 1)\n  -->\n"), "tutorial/01.md:5:", "indented")
        self.assertClean(self.page("- step\n\n  <!--\n    (car 1)\n  -->\n"))
        self.assertClean(self.page("- step\n\n  <!--\n\n  hidden\n  -->\n"))

    def test_a_lazy_continuation_line_keeps_the_comment_in_the_list_item(self):
        # Why: 段落の続きの行(遅延継続)は項目を閉じないので、その後に項目の中で開いた注釈は、項目の中で
        # 閉じなければならない。字下げの判定は、閉じたと読む側(断る側)のまま数える。
        self.assertProblem(self.page("- item text\nwrapped\n  <!--\n  x\n-->\n"), "tutorial/01.md:5:", "comment")
        self.assertProblem(self.page("- returns true\n#t when x\n  <!--\n  x\n-->\n"), "tutorial/01.md:5:", "comment")
        self.assertProblem(self.page("- a\n  - b\nwrapped\n  <!--\n  x\n-->\n"), "tutorial/01.md:6:", "comment")
        self.assertClean(self.page("- item text\nwrapped\n\n  more\n"))
        self.assertClean(self.page("- a\nwrapped\n\n<!--\nx\n-->\n"))
        self.assertProblem(self.page("- item text\nwrapped\n\n      (car 1)\n"), "indented")

    def test_a_numbered_line_starts_an_item_unless_it_interrupts_a_paragraph(self):
        # Why: 1 以外で始まる番号の行が項目にならないのは、同じ入れ物の段落に割り込むときだけである。
        for body in ["- a\nwrapped\n2. x\n   <!--\n```lisp\nx\n```\n-->\n",
                     "# Steps\n2. second\n   <!--\n```lisp\nx\n```\n-->\n",
                     "text\n\n***\n2. x\n   <!--\n```lisp\nx\n```\n-->\n",
                     "Title\n=====\n2. x\n   <!--\n```lisp\nx\n```\n-->\n"]:
            with self.subTest(body=body):
                self.assertProblem(self.page(body), "comment")
        self.assertProblem(self.page("- a\n  2. x\n\n      (car 1)\n"), "tutorial/01.md:4:", "indented")
        self.assertClean(self.page("- a\nwrapped\n2. x\n  <!--\n```lisp\nx\n```\n-->\n"))

    def test_a_numbered_line_right_after_a_paragraph_line_is_refused(self):
        # Why: 段落の入れ物(引用、表、項目の印の行の中身)を細かく追うと見逃しが残るので、段落の行の直後の、
        # 項目を閉じない 1 以外の番号の行は、項目か段落の続きかによらず断る。
        for body in ["- > q\n  2.      (car 1)\n", "> text\n2.      (car 1)\n", "| a | b |\n|---|---|\n2.      (car 1)\n",
                     "\n===\n2. x\n\n     (car 1)\n", "text\n2. x\n"]:
            with self.subTest(body=body):
                self.assertProblem(self.page(body), "numbered")
        self.assertProblem(self.page("text\n> 2.      (car 1)\n"), "indented")
        # 項目の中身が見出しや区切り線なら、次の番号の行は段落に割り込まない(項目として中身を確かめる)。
        self.assertProblem(self.page("- # H\n  2.      (car 1)\n"), "indented")
        self.assertProblem(self.page("- ***\n  2.      (car 1)\n"), "indented")
        self.assertClean(self.page("1. a\n2. b\n3. c\n"))
        self.assertClean(self.page("> 1. a\n> 2. b\n"))

    def test_a_numbered_line_after_a_paragraph_is_refused_when_only_held_items_close(self):
        # Why: held には、HTML のブロックの中の項目や、空行を越えて残る項目など、表示では開いていない項目も
        # 入る。それで項目を閉じると読むと、表示では段落の続きの番号の行を項目として積み、後ろの字下げを
        # 深い基準で数えてしまうので、断る。
        self.assertProblem(self.page("<div>\n- a\n\n  text\n2. y\n3. z\n\n     (car 1)\n"),
                           "tutorial/01.md:5:", "numbered")
        self.assertProblem(self.page("<div>\n- a\n\n  text\n2. y\n3. z\n\n     (car 1)\n"),
                           "tutorial/01.md:8:", "indented")
        # HTML のブロックの行の後の遅延継続で残した項目も、表示では閉じていることがある。
        self.assertProblem(self.page("- <div>\ntext\n2. y\n3. z\n\n     (car 1)\n"), "tutorial/01.md:3:", "numbered")
        # 前の遅延継続で held があっても同じである。段落に割り込む HTML のブロックの開きの行も、表示では
        # 遅延継続にならずに項目を閉じる。
        for body in ["- a\nb\n- <div>\nx\n\n  text\n2. y\n\n     (car 1)\n",
                     "- a\nb\n  <div>\nx\n\n  text\n2. y\n\n     (car 1)\n",
                     "- a\n<div>\n\n  text\n2. y\n\n     (car 1)\n",
                     "1. a\n<details>\n\n   text\n2. y\n\n      (car 1)\n"]:
            with self.subTest(body=body):
                self.assertProblem(self.page(body), "numbered")
        # 項目の印の行で始まった HTML のブロックだけを、その項目とともに終える。
        for body in ["- <div>\n\n<div>\n- a\n\n  text\n2. y\n3. z\n\n     (car 1)\n",
                     "<div>\n- <p>\n- a\n\n  text\n2. y\n3. z\n\n     (car 1)\n"]:
            with self.subTest(body=body):
                self.assertProblem(self.page(body), "indented")
        # 行頭の注釈の行も、項目の中身の桁に届かなければ、項目とともに HTML のブロックを終える。`search` は
        # GitHub の描画系では HTML のブロックを始めないので、項目とともに終えると読まない(空行まで続くと読む)。
        # 表や見出しの下線でありうる行の後の行も、表示では遅延継続にならずに項目を閉じることがある。
        for body in ["- <details>\n<!--\nnote\n-->\n  Some text\n2. Next\n\n     (car 1)\n",
                     "- <div>\n<!-- c -->\n  x\n2. y\n\n     (car 1)\n",
                     "1. <div>\n  <!-- c -->\n   x\n2. y\n\n     (car 1)\n",
                     "- <search>t\nx\n<span>\n  - b\n\n      (car 1)\n",
                     "- a\n  ===\nx\n2. y\n\n     (car 1)\n", "- a\n  --\nx\n2. y\n\n     (car 1)\n",
                     "- | a |\n  |---|\nx\n2. y\n\n     (car 1)\n", "- <div>\n- a\n  ===\nx\n2. y\n\n     (car 1)\n",
                     "- a\n  ===\n  <span>\nx\n2. y\n\n     (car 1)\n",
                     "- a\n  ===\n  <span>\n  - b\n\n      (car 1)\n"]:
            with self.subTest(body=body):
                self.assertTrue(self.page(body), body)
        self.assertProblem(self.page("- <search>text\nx\n  <!--\n```lisp\nz\n```\n-->\n"), "comment")
        # 項目とともに HTML のブロックを終えた注釈は、HTML のブロックの中のものではない(空行を越えてよい)。
        self.assertClean(self.page("- <details>\n<!--\nnote\n\nmore\n-->\n\ntext\n"))
        # 前の遅延継続で held に残した項目も、注釈の閉じの判定に残す(`<search>` の行は、描画系によって
        # 遅延継続か HTML のブロックかが分かれる)。
        self.assertProblem(self.page("- a\nb\n<search>\nx\n  <!--\n```lisp\nz\n```\n-->\n"),
                           "tutorial/01.md:6:", "comment")
        # held の無い、同じリストの兄弟の項目は、これまでどおり項目と読む。空行の後の番号の行と、段落に
        # 割り込める箇条書きの印の行も、項目と読む。普通の遅延継続の後に開いた項目は、表示でも開いている。
        for body in ["1. a\n2. b\n3. c\n", "- a\n  - b\n2. c\n", "<div>\n- a\n\n2. y\n",
                     "<div>\n- a\n\n  text\n- y\n", "- a\nwrapped\n- b\n  text\n2. c\n",
                     # 項目の中で始まった HTML のブロックは、その項目を閉じる行で終わる(次の項目は項目である)。
                     '1. <img src="x.png">\n2. b\n3. c\n', "1. <p>a</p>\n2. b\n3. c\n",
                     "1. <details>\n   text\n2. next\n   more\n3. third\n", "1. <details>\n2. b\n3. c\n4. d\n",
                     # HTML のブロックの中の番号の行は生の HTML である。
                     "<span>\n- <div>\n3. z\n", "1. x\n  <div>\n2. y\n",
                     # 段落に割り込む HTML のブロックが閉じるのは、その行より深い項目だけである。
                     "- a\n  - b\n  <div>\n\n  text\n2. c\n",
                     # タグだけの行で始まった項目の中の HTML のブロックも、その項目の中では続く。
                     "1. x\n- <br/>\n- <div class=x>y\n    - x\n",
                     # 見出しの下線は1行で、その後の段落の文やタグだけの行は、普通に読む。
                     "- a\n  ===\n  text\n  <span>\n  - b\n", "- b\n--\n1. x\ny\n  2. z\n"]:
            with self.subTest(body=body):
                self.assertClean(self.page(body))

    def test_lines_that_close_items_after_quotes_tables_and_nested_items_are_followed(self):
        # Why: 項目の中の引用の見出しの下線、新しい引用の中のタグだけの行(HTML のブロックを始める)、後ろに
        # \f か \v が付いた `-` だけの行(1列の表の区切りの行)の後の行は、表示では遅延継続にならずに項目を
        # 閉じる。同じ行で入れ子にした項目(`- - a`)の内側の項目も開いている。
        for body in ["- > a\n  > ===\nx\n2. y\n\n     (car 1)\n",
                     "- a\n\n  > b\n  > --\nx\n2. y\n\n     (car 1)\n",
                     "- a\n  > <span>\nx\n2. y\n\n     (car 1)\n",
                     "text\n- > <span>\nx\n2. y\n\n     (car 1)\n",
                     "- a\n  ---\x0c\nx\n2. y\n\n     (car 1)\n",
                     "- a\n  -\x0c\nx\n2. y\n\n     (car 1)\n",
                     "- a\n  --\x0b\nx\n2. y\n\n     (car 1)\n",
                     "- a\n  ---\t\x0c\n  <span>\n  - b\n\n      (car 1)\n",
                     "1. - a\n   <span>\n   - b\n\n        (car 1)\n",
                     "- - a\n   <span>\n  - b\n\n       (car 1)\n",
                     "- - a\n    <!--\n  x\n\n      (car 1)\n",
                     # 引用の中で始まった HTML のブロックは、引用の行が続くあいだ続く。
                     "- > <span>\n  > b\nx\n2. y\n\n     (car 1)\n",
                     "- - <div>\n  > <span>\n  > b\nx\n2. y\n\n     (car 1)\n",
                     "- > q\n  > ===\n  > <span>\nx\n2. y\n\n     (car 1)\n",
                     # 項目の印の行の引用は、前の引用の段落の続きではない。
                     "> a\n- > <span>\nx\n2. y\n\n     (car 1)\n"]:
            with self.subTest(body=body):
                self.assertTrue(self.page(body), body)
        # 内側の項目とともに終わる注釈の後ろのリンクは、表示される。
        self.assertProblem(self.page("1. - a\n     <!--\n   x\n   [l](L.md)\n"), "L.md")
        # 同じ引用の中の段落の続きのタグだけの行と、入れ子の項目の中の段落は、これまでどおり読む。内側の
        # 項目の中で始まった HTML のブロックは、内側の項目の中身の桁に届かない注釈の行で終わる。
        for body in ["- a\n  > b\n  > <span>\n", "- - a\n    b\n  c\n", "1. - a\n   - b\n2. c\n",
                     "- - a\n\n      (car 1)\n", "- - <div>\n  <!--\n  x\n\n  more\n  -->\n",
                     # 引用の中の HTML のブロックは、項目の印の行、空の引用の行、空行で終わる。
                     "- > <span>\n- > b\nx\n2. y\n", "- > <span>\n  >\n  > b\nx\n2. y\n",
                     "- > <span>\n\n  > b\nx\n2. y\n",
                     # 遅延継続の後に同じ行で入れ子にした項目も、内側まで表示で開いている。
                     "- a\nb\n- - c\nx\n  2. y\n", "- a\nb\n- - c\nx\n\n  d\n2. y\n"]:
            with self.subTest(body=body):
                self.assertClean(self.page(body))

    def test_tag_lines_after_possible_underlines_in_quotes_are_refused(self):
        # Why: 引用の中で下線と言い切らなかった行の後は、段落の入れ物の読みが重なるので、段落が続くあいだの引用の
        # 中のタグだけの行は、段落の続きか HTML のブロックの初めかを決めずに断る。
        for body in ["> - > [r]: /u \"t\n>   > ===\n> y\n>   > x\n> >   <span>\n",
                     "> > [r]: /u\n>> ===\n> x\ny\n> <span>\n", "> > [^1]: n\n> > ---\n> > <span>\n",
                     "- > [r]: /u\n  > -\n  > > <span>\nx\n2. y\n\n     (car 1)\n"]:
            with self.subTest(body=body):
                self.assertProblem(self.page(body), ":", "tag-only line in a quote after a possible heading underline")
        # 段落の外、項目の印の行、項目を閉じる行、下線と言い切った行の後と、ほかの段落の行は、断らない。
        for body in ["> > [r]: /u\n>> ===\n\n> <span>\n", "> > [r]: /u\n>> ===\n- > <span>\n",
                     "- > [r]: /u\n  > ===\n> <span>\nx\n<span>\n- c\n\n    (car 1)\n", "- > [r]: /u\n  > ===\nx\n> <span>\n",
                     "> > a\n>> ===\n> <span>\n", "> > [r]: /u\n>> ===\n# h\n> <span>\n",
                     "> > [r]: /u\n>> ===\n> <div>\n> <span>\n"]:
            with self.subTest(body=body):
                self.assertClean(self.page(body))

    def test_containers_inside_quotes_are_followed(self):
        # Why: 引用の中の HTML のブロックは、引用と、その中の項目の入れ物がすべて続く行でだけ続く。引用が浅く
        # なる行、項目を閉じる行、フェンスや注釈の行の後の引用の行は、新しい段落で、後の行は遅延継続になる。
        for body in ["> > <span>\n> c\nx\n<span>\n- a\n\n    (car 1)\n",
                     "- > <div>\n> b\nx\n<span>\n- c\n\n    (car 1)\n",
                     "- a\n  - > <span>\n  > b\nx\n<span>\n- c\n\n    (car 1)\n",
                     "- - > <span>\n  > b\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> <span>\n```text\nz\n```\n> b\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> <span>\n<!-- n -->\n> b\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> - <span>\n> b\nx\n<span>\n- a\n\n    (car 1)\n",
                     "> - a\n>   <div>\n> b\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> - a\n>\n>   <span>\n> b\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> a\n> 2. <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     # 引用の印の後ろの空白3つまでと、引用の中の項目の印の後ろも、引用の中身として読む。引用が
                     # 深くなる行は、前の引用の段落の続きではない。
                     "- > a\n  >  --\nx\n2. y\n\n     (car 1)\n",
                     "- > a\n  >    ===\nx\n2. y\n\n     (car 1)\n",
                     "- a\n  >  <span>\nx\n2. y\n\n     (car 1)\n",
                     "- a\n  >  <div>\nx\n2. y\n\n     (car 1)\n",
                     "- > b\n  > > <span>\nx\n2. y\n\n     (car 1)\n",
                     "- a\n  > - <span>\nx\n2. y\n\n     (car 1)\n",
                     "- a\n  > - <div>\nx\n2. y\n\n     (car 1)\n",
                     "- a\n  > 1. <span>\nx\n2. y\n\n     (car 1)\n",
                     "- > - a\n  >   ===\nx\n2. y\n\n     (car 1)\n",
                     # 引用の中の段落の初めの `-` だけの行は下線でなく、次のタグだけの行は段落の続きである。
                     "> --\n> <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     # 引用の中の入れ物の一部が続かない行、HTML のブロックの続きの行(新しい入れ物を開かない)、
                     # 空行の後の引用の行、引用の段落の後の HTML のブロックの後の引用の行、引用の段落でない段落の
                     # 後の引用の行は、前の入れ物の中の段落の続きでも HTML のブロックの続きでもない。
                     "- > - b\n  > > <span>\nx\n2. y\n\n     (car 1)\n",
                     "- > <span>\n  > > b\n  > c\nx\n2. y\n\n     (car 1)\n",
                     "- > - a\n\n  >   <span>\n  > b\nx\n2. y\n\n     (car 1)\n",
                     "- > a\n<span>\n  > <span>\nx\n2. y\n\n     (car 1)\n",
                     "- > # H\nx\n  > <span>\ny\n2. z\n\n     (car 1)\n",
                     # 引用の中の空の項目も、段落の後でなければ開き、中身の桁に届かない行で閉じる。
                     "> -\n>   <span>\n> b\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> - \n>   <span>\n> b\nx\n<span>\n- c\n\n    (car 1)\n",
                     "- > -\n  > <span>\nx\n2. y\n\n     (car 1)\n",
                     "- > -\n  >  <span>\n  > b\nx\n2. y\n\n     (car 1)\n",
                     # 引用の中の遅延継続の行の後も、段落の入れ物は開いている(続く入れ物の少ない行のタグだけの
                     # 行は HTML のブロックを始め、すべての入れ物が続く行は段落の続きか見出しの下線である)。
                     "- > - a\n  > b\n  > <span>\nx\n2. y\n\n     (car 1)\n",
                     "> > b\n> c\n> > <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     "- > q\n  --\n  > --\nx\n2. y\n\n     (car 1)\n",
                     "- > q\n  ===\n  > ===\nx\n2. y\n\n     (car 1)\n",
                     # 引用の中の見出しの後のタグだけの行と、新しい入れ物の中の 1 以外の番号の項目。
                     "- > a\n  > # H\n  > <span>\nx\n2. y\n\n     (car 1)\n",
                     "- > a\n  > > 2. <span>\nx\n2. y\n\n     (car 1)\n",
                     "- > - a\n  > 2. <span>\nx\n2. y\n\n     (car 1)\n",
                     "- > - a\n  > > 2. <span>\nx\n2. y\n\n     (car 1)\n",
                     # HTML のブロックの中では新しい入れ物を開かないので、項目や引用の印だけの行も続きの行である。
                     "- > <div>\n  > -\n  > b\nx\n2. y\n\n     (car 1)\n",
                     "- > <div>\n  > 1.\n  > b\nx\n2. y\n\n     (car 1)\n",
                     "- > <div>\n  > >\n  > b\nx\n2. y\n\n     (car 1)\n",
                     # 遅延継続の `=` か `-` だけの行と、見出しの下線の次の行は下線でなく、次の引用の行のタグだけの
                     # 行は段落の続きである。
                     "> b\n--\n> <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     ">===\n===\n>   </span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> a\n> ===\n> --\n> <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> a\n> --\n> ==\n> <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     # 参照の定義だけの段落の後の `=` か `-` だけの行は下線にならない。定義の形で始まる段落の後の
                     # その行は、段落の続きと読み、後の遅延継続が閉じる項目を開いていないことがあると読む。
                     "> [r]: /u\n> ===\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> [r]: /u\n> --\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> [^1]: a\n> ==\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> [r]: /u\n> ==\n> <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> [r]:\n> /u\n> ===\nx\n<span>\n- c\n\n    (car 1)\n",
                     "- a\n\n  [r]: /u\n  ===\nx\n<span>\n- c\n\n    (car 1)\n",
                     # 見出しの下線でありうる行の次の行は、新しい段落の初めの行でありうるので、下線と読まない。
                     "- a\n  ===\n  ===\nx\n<span>\n- c\n\n    (car 1)\n",
                     "- > [r]: /u\n  > text\n  > ===\n  > <span>\nx\n2. y\n\n     (car 1)\n",
                     # \f か \v だけの中身は空ではない(段落の文である)。
                     "> - \x0c\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> 1. \x0b\nx\n<span>\n- c\n\n    (car 1)\n",
                     "- > <div>\n  > \x0c\n  > b\nx\n2. y\n\n     (car 1)\n",
                     ">\x0c\nx\n<span>\n- c\n\n    (car 1)\n",
                     "- > a\n  > - \x0c\n  > <span>\nx\n2. y\n\n     (car 1)\n",
                     # 段落に割り込む引用の行は、新しい段落の初めの行である。
                     "a\n> [r]: /u\n> ===\nx\n<span>\n- c\n\n    (car 1)\n",
                     "- > a\n  > # H\n  > 2. <span>\nx\n2. y\n\n     (car 1)\n",
                     "- > # H\n  x\n  > 2. <span>\ny\n2. z\n\n     (car 1)\n",
                     # 入れ物の一部だけが続くタグだけの行の HTML のブロックは、続いた入れ物の中で続く。
                     "- > - a\n  > <span>\n  > b\nx\n2. y\n\n     (car 1)\n",
                     # 前に \f か \v が付いた1列の表の区切りの行と、引用の中の1列の表の区切りの行。
                     "- a\n  \x0c---\nx\n2. y\n\n     (car 1)\n",
                     "- a\n  \x0b-\nx\n2. y\n\n     (car 1)\n",
                     "- > a\n  > ---\x0c\nx\n2. y\n\n     (car 1)\n",
                     "- > a\n  > ---\x0b\nx\n2. y\n\n     (car 1)\n",
                     "- > a\n  > :-\nx\n2. y\n\n     (car 1)\n",
                     # 見出しの下線でありうる行の次の行は、新しい段落の初めの行でありうるので、定義の形かを見る。
                     "- a\n  ===\n  [r]: /u\n  ===\nx\n<span>\n- c\n\n    (car 1)\n",
                     "1. a\n   --\n   [r]: /u\n   --\nx\n<span>\n- c\n\n    (car 1)\n",
                     "- a\n  ===\n  [^1]: b\n  ===\nx\n<span>\n- c\n\n    (car 1)\n",
                     # 行の中でラベルが閉じない `[` で始まる段落は、次の行に続く定義でありうる。
                     "> [r\n> s]: /u\n> ===\nx\n<span>\n- c\n\n    (car 1)\n",
                     "- [r\n  s]: /u\n  ===\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> [\n> r]: /u\n> ===\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> [r\\\n> s]: /u\n> ===\nx\n<span>\n- c\n\n    (car 1)\n",
                     # 段落でない引用の後の、引用の外の行は引用を閉じ、後の引用の行は新しい引用である。
                     "> - note\n>\ntext\n>   more\n> <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> 1. # H\ntext\n>    more\n> <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> - ***\ns\n>   a\n> <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> -\ns\n>   a\n> <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> - a\n# H\n>   more\n> <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> - a\n- b\n  >   more\n  > <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> - a\n<div>\n\n>   b\n> <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     # 遅延継続の `--` は、定義のタイトルやラベルの途中でありうる(定義の形の読みを消さない)。
                     "> [r]: /u\n> \"t\n--\n> u\"\n> ===\nx\n<span>\n- c\n\n    (car 1)\n",
                     "- [r]: /u\n  \"t\n--\n  u\"\n  ===\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> [r\n--\n> s]: /u\n> ===\nx\n<span>\n- c\n\n    (car 1)\n",
                     "- [r\n--\n  s]: /u\n  ===\nx\n<span>\n- c\n\n    (car 1)\n",
                     # 開いていないことがある項目を閉じる引用の行は、前の引用の段落の続きでありうる。
                     "- a\n  --\n--\n   > x\n> <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     "- > [r\n  > ===\nx\n  > y\n> <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     # その行は新しい引用の初めの行でもありうるので、`=` か `-` だけの行は下線と言い切らない。
                     "- a\n==\nx\n   > x\n> ===\nx\n<span>\n- c\n\n    (car 1)\n",
                     "  - > a\n==\nx\n  > ===\nx\n<span>\n- c\n\n    (car 1)\n",
                     "- a\n   > x\n==\n--\n> --\nx\n<span>\n- c\n\n    (car 1)\n",
                     # 定義の形で始まる段落の後の下線の形の `---` は、区切り線とも読まない。
                     "[r]: /u\n---\n2. c\n\n    (car 1)\n", "> [r]: /u\n> ---\nx\n<span>\n- c\n\n    (car 1)\n",
                     "[r\n---\n<span>\n- c\n\n    (car 1)\n",
                     # 開いていないことがある項目を閉じる `---` と、下線と言い切らなかった引用の行の後の `---` も同じ。
                     "- a\n  ==\n[r]: /u\n---\n2. c\n\n    (car 1)\n", "1. a\n   ==\n[^1]: n\n----\n2. c\n\n    (car 1)\n",
                     "> [r]: /u\n> a\n> ===\n[r]: /u\n---\n2. c\n\n    (car 1)\n",
                     "> [r]: /u\n> a\n> ---\n[r]: /u\n---\n2. c\n\n    (car 1)\n",
                     "- a\n  ==\nx\n   > x\n> ===\n[r]: /u\n---\n2. c\n\n    (car 1)\n",
                     # 字下げの足りないタグだけの行は遅延継続にならず、HTML のブロックを始めて項目を閉じることがある。
                     "- a\n<span>\n\n  > x\n> <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     "- a\n<span>\n\n  b\n2. c\n\n    (car 1)\n",
                     "> a\n<a href=\"u\">\n\n  b\n2. c\n\n    (car 1)\n",
                     # 下線と言い切らなかった引用の行の後の、入れ物が浅くなる行は、浅い入れ物の新しい段落でありうる。
                     "> > [r]: /u\n> x\n>> ---\n> x\n> <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> > [r]: /u\n> x\n>> --\n> x\n> <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> > [r]: /u\n> x\n>> ===\n> x\n> <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> - [r]: /u\n> x\n>   ---\n> x\n> <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> > [r]: /u\nx\n>> ---\n> x\n> <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     # その段落は深い入れ物の中で開いたままのこともあるので、深い入れ物の読みも残す。
                     "> > [r]: /u\n>> ===\n> x\n>> <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> > [r]: /u\n>> ---\n> x\n> y\n>> <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> > [^1]: n\n> > ===\n> x\n> > <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     "- a\n==\nx\n   > > x\n> > ===\n> x\n> > <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> - x\n  > > [r]: /u\n> > ---\n>   [^1]: n\n  > > <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     # 読みは2つに収まらないので、段落が終わるまで、引用の行はどれも段落の続きでありうると読む。
                     "> - > [r]: /u \"t\n>   > ===\n> y\n>   > x\n> >   <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> > - [r]: /u \"t\n>>   ==\n> y\n> >   x\n>> <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> > > [r]: /u \"t\n>>> ===\n>> x\n> y\n>> <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> > - [r]: /u\n>   > x\n>>   ==\n> ===\n>>   ==\n  > > <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     # 引用の外の遅延継続の行の後も同じである。
                     "  > > [r]: /u\n>   [^1]: n\n> > ===\n> x\nx\n> <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> > [^1]: n\n  > x\n> > ---\n> [r]: /u\nx\n> <span>\nx\n<span>\n- c\n\n    (car 1)\n"]:
            with self.subTest(body=body):
                self.assertTrue(self.page(body), body)
        # 引用の中の項目の中身の続きの行は HTML のブロックの続きで、遅延継続の後の引用の行は段落の続きである。
        # 空の項目の印は段落に割り込めないので、引用の中の段落の続きである。
        for body in ["> - <span>\n>   b\nx\n<span>\n- a\n", "- > a\nx\n  > <span>\n", "> - a\nx\n>   <span>\n",
                     "> <span>\n> > b\nx\n<span>\n- a\n", "- > a\nx\n  > <span>\ny\n2. z\n",
                     "- > a\n  > *\nx\n2. y\n", "> # H\nx\n> <span>\ny\n<span>\n- c\n\n    (car 1)\n",
                     # 新しい入れ物の段落と、HTML のブロックか見出しの後の段落の入れ物は、そこから始まる。
                     "- > - a\n  > > c\n  > > <span>\nx\n2. y\n", "- > - <span>\n  > b\n  > <span>\nx\n2. y\n",
                     "- > - a\n  >   ==\n  > c\n  > <span>\nx\n2. y\n",
                     # 遅延継続の後の引用の下線は、段落と同じ入れ物の見出しの下線である。
                     "> a\nb\n> ==\nx\n<span>\n- c\n\n    (car 1)\n", "[r]: /u\n===\n",
                     # 定義の形でない `[` で始まる段落の下線と、項目の印の行で始まる段落の下線は、見出しの下線である。
                     "> [a] b\n> ===\n> <span>\nx\n<span>\n- c\n\n    (car 1)\n",
                     "> [r]: /u\n- a\n  b\n  ===\n  c\n  <span>\n  - d\n\n       (car 1)\n",
                     # 項目の印の行は定義の形の段落を閉じ、`\f` だけの中身の項目は引用の段落に割り込む。
                     "[r]: /u\n- b\n  c\n  ===\n  2. y\n", "> a\n> - \x0c\n> <span>\nx\n===\n2. y\n",
                     # 下線の形でない区切り線は、定義の形で始まる段落の後でも区切り線である。
                     "[r]: /u\n- - -\n2. c\n", "> [r]: /u\n> - - -\nx\n<span>\n- c\n\n    (car 1)\n",
                     # 段落の外、遅延継続の行、引用で始まった段落の後の `---` と、定義の形でない段落の後の
                     # 下線と読まなかった `---` は、区切り線である。
                     "[r]: /u\n\n---\n2. c\n", "- [r]: /u\n---\nx\n===\n2. y\n", "> [r]: /u\n---\n2. c\n",
                     "a\n==\n==\n---\n2. y\n",
                     # 定義の形で始まる引用の段落の、下線の形でない続きの行は、下線でありうる行ではない。
                     "- > [r]: /u\n  > a\nx\n2. y\n",
                     # 項目の印の行の引用は新しい引用で、前の段落の浅い入れ物の読みを続けない。
                     "> > [r]: /u\n>> ===\n> x\n- > <span>\nx\n<span>\n- c\n\n    (car 1)\n"]:
            with self.subTest(body=body):
                self.assertClean(self.page(body))

    def test_setext_underlines_follow_the_paragraph_container(self):
        # Why: 項目を閉じる位置の `===` は段落の遅延継続で、見出しではない(項目は開いたまま)。
        self.assertProblem(self.page("- a\n===\n  <!--\n```lisp\nx\n```\n-->\n"), "tutorial/01.md:4:", "comment")
        self.assertProblem(self.page("- a\nwrapped\n===\n  <!--\n```lisp\nx\n```\n-->\n"), "comment")
        # 項目の印の行の直後の下線は下線と読まず、次の番号の行を断る。`-` の下線も見出しにする。
        self.assertProblem(self.page("- a\n    ===\n    2.      (car 1)\n"), "tutorial/01.md:3:")
        self.assertProblem(self.page("Title\n--\n2. x\n   <!--\n```lisp\nx\n```\n-->\n"), "comment")
        self.assertClean(self.page("Title\n-\n\ntext\n"))
        # 下線と読むのは、前の行が項目の印の行でも引用の行でもない段落の文のときだけにする(断る側)。
        for body in ["- > # H\n  ===\n  2. x\n\n      (car 1)\n", "- >\n  ===\n  2. x\n\n      (car 1)\n",
                     "- <!-- c -->\n  ===\n  2. x\n\n      (car 1)\n", "- -\n  ===\n  2. x\n\n      (car 1)\n",
                     "- - > # H\n    ===\n    2. x\n\n        (car 1)\n", "> # H\n===\n2. x\n\n     (car 1)\n"]:
            with self.subTest(body=body):
                self.assertTrue(self.page(body))
        self.assertClean(self.page("- a\n  b\n  ===\n  2. x\n"))
        self.assertClean(self.page("> q\n- b\n  c\n  ===\n  2. x\n"))
        # 段落の途中の引用の行や、同じ行で入れ子にした項目の中の引用も、引用で始まった段落として扱う。
        for body in ["- a\n  > b\n  ===\nd\n  <!--\n```lisp\nx\n```\n-->\n",
                     "- - > a\n    b\n    ===\nc\n   <!--\n```lisp\nx\n```\n-->\n"]:
            with self.subTest(body=body):
                self.assertProblem(self.page(body), "comment")
        # 引用の段落の途中の、タグだけの行(段落に割り込めない)は段落の続きで、段落を閉じない。
        for body in ["- > a\n  > <br>\nb\n  <!--\n```lisp\nx\n```\n-->\n",
                     "- > a\n  > <span>\nb\n  <!--\n```lisp\nx\n```\n-->\n",
                     "- > a\n  > <br>\n  b\n  ===\nc\n  <!--\n```lisp\nx\n```\n-->\n",
                     # GitHub の描画系の一覧に無い search や、名前の後に空白も > も無い picture は割り込めない。
                     "- > a\n  > <search>\nb\n  <!--\n```lisp\nx\n```\n-->\n",
                     "- > a\n  > <picture>\nb\n  <!--\n```lisp\nx\n```\n-->\n",
                     # 文が続く search の行は、引用の最初の行でも種類6でも種類7でもなく、段落を開く。
                     "- > <search class=x>text\nb\n  <!--\n```lisp\nx\n```\n-->\n",
                     "- > <search>text\nb\n  <!--\n```lisp\nx\n```\n-->\n"]:
            with self.subTest(body=body):
                self.assertProblem(self.page(body), "comment")
        # 空の引用の行、引用の中の見出し、区切り線、ブロックの要素の HTML の後や、空行の後は、
        # 引用の段落が続いていない。
        for body in ["> a\n\nTitle\n=====\n2. x\n", "> a\n>\nTitle\n===\n2. x\n", "> # H\nb\n===\n2. x\n",
                     ">\nb\n===\n2. x\n", "> ***\nb\n===\n2. x\n", "> > # H\nb\n===\n2. x\n",
                     "> <div>\nb\n===\n2. x\n", "> <br>\nb\n===\n2. x\n", "> a\n> <div>\nb\n===\n2. x\n",
                     "> a\n> </div>\nb\n===\n2. x\n", "> a\n> <div/>\nb\n===\n2. x\n",
                     "> a\n> <DIV>\nb\n===\n2. x\n", "> a\n> <div\nb\n===\n2. x\n", ">    x\n", "- >    x\n"]:
            with self.subTest(body=body):
                self.assertClean(self.page(body))
        # 引用で始まった段落は、`>` の無い続きの行の後も引用の中の段落なので、その後の行も下線と読まない。
        for body in ["- > a\n  b\n  ===\nc\n  <!--\n```lisp\nx\n```\n-->\n",
                     "- > a\n  b\n  --\nc\n  <!--\n```lisp\nx\n```\n-->\n",
                     "- > a\nb\n  ===\nc\n  <!--\n```lisp\nx\n```\n-->\n",
                     "1. > Note: a\n   b\n   ===\nc\n   <!--\n```lisp\nx\n```\n-->\n"]:
            with self.subTest(body=body):
                self.assertProblem(self.page(body), "comment")
        # 空行や行頭の注釈の後の行は段落の文に続かないので、下線にならない。
        for body in ["a\n\n===\n2. x\n\n     (car 1)\n", "a\n<!-- c -->\n===\n2. x\n\n     (car 1)\n"]:
            with self.subTest(body=body):
                self.assertProblem(self.page(body), "numbered")
        # 項目の中身が見出しや区切り線なら、次の行は下線にならない(段落の文になる)。
        for body in ["- # H\n  ===\n  2. x\n\n      (car 1)\n", "- ***\n  ===\n  2. x\n\n      (car 1)\n",
                     "- # H\n  --\n  2. x\n\n      (car 1)\n", "- - # H\n    ===\n    2. x\n\n        (car 1)\n"]:
            with self.subTest(body=body):
                self.assertProblem(self.page(body), "numbered")

    def test_lines_in_an_html_block_do_not_open_list_items(self):
        self.assertProblem(self.page("<div>\n- a\n\n    (car 1)\n"), "tutorial/01.md:4:", "indented")
        self.assertProblem(self.page("</div>\n- a\n\n    (car 1)\n"), "tutorial/01.md:4:", "indented")
        self.assertProblem(self.page("- <div>\n  - b\n\n      (car 1)\n"), "tutorial/01.md:4:", "indented")
        # 同じ行で入れ子にした項目の中身も、HTML のブロックの始まりと読む。
        self.assertProblem(self.page("- - <div>\n    - x\n\n        (car 1)\n"), "tutorial/01.md:4:", "indented")
        self.assertProblem(self.page("1. - <div>\n     - x\n\n         (car 1)\n"), "tutorial/01.md:4:", "indented")
        self.assertProblem(self.page("- - <script>\n    - x\n      </script>\n"), "tutorial/01.md:1:", "HTML block")
        # タグだけの行(どのタグ名でも)と、ブロックの要素の名前で始まる行は、HTML のブロックを始める。
        self.assertProblem(self.page("- <custom-el>\n  - b\n\n      (car 1)\n"), "tutorial/01.md:4:", "indented")
        self.assertProblem(self.page("- <a href=\"x\">\n  - b\n\n      (car 1)\n"), "tutorial/01.md:4:", "indented")
        self.assertProblem(self.page("- <div class=x>y\n  - b\n\n      (car 1)\n"), "tutorial/01.md:4:", "indented")
        for body in ["- </span>\n  - b\n\n      (car 1)\n", "- </div> after\n  - b\n\n      (car 1)\n",
                     "- <DIV class=x>y\n  - b\n\n      (car 1)\n", "- <hr/> t\n  - b\n\n      (car 1)\n",
                     "- <br/>\n  - b\n\n      (car 1)\n", "- <h2 class=x>T</h2>\n  - b\n\n      (car 1)\n",
                     "- <source src=x> t\n  - b\n\n      (car 1)\n", "- </span >\n  - b\n\n      (car 1)\n",
                     "- <a href = \"x\">\n  - b\n\n      (car 1)\n"]:
            with self.subTest(body=body):
                self.assertProblem(self.page(body), "tutorial/01.md:4:", "indented")
        # 同じ行で入れ子にした項目の印の後ろに5つ以上の空白があれば、その中身はコードブロックになる。
        self.assertProblem(self.page("- -     (car 1)\n"), "tutorial/01.md:1:", "indented")
        self.assertProblem(self.page("1. -     <div>\n"), "tutorial/01.md:1:", "indented")
        # オートリンクや、文が続くインラインの HTML は、HTML のブロックを始めない。
        for body in ["- <https://example.com>\n- b\n  - c\n    - d\n",
                     "1. <a href=\"x\">X</a> site\n2. b\n   - c\n     - d\n",
                     "- <kbd>C</kbd> key\n- b\n  - c\n    - d\n",
                     "<kbd>C</kbd> stops it.\n```text\nx\n```\n", "- <progress> x\n- b\n  - c\n    - d\n"]:
            with self.subTest(body=body):
                self.assertClean(self.page(body))
        # 行頭の注釈の行は、続いている HTML のブロックを終えない。
        self.assertProblem(self.page("<div>\n<!-- c -->\n- a\n\n    (car 1)\n"), "tutorial/01.md:5:", "indented")
        self.assertProblem(self.page("<div>\n- a\n<!-- c -->\n  - b\n\n      (car 1)\n"),
                           "tutorial/01.md:6:", "indented")
        # HTML のブロックの中の `<!--` は生の HTML で、ブロックは空行で終わる。空行を越える注釈は断る。
        self.assertProblem(self.page("</div>\n<!--\n\n    (car 1)\n"), "tutorial/01.md:3:", "blank line")
        self.assertEqual(len([p for p in self.page("<div>\n<!--\n\n\nx\n\n-->\n") if "blank line" in p]), 1)
        self.assertClean(self.page("<div>\n<!--\nnote\n-->\n</div>\n"))
        self.assertClean(self.page("<!--\n\nnote\n-->\n"))
        # 段落に割り込めない HTML の行の後の `- a` は項目でありうるので、注釈の閉じの判定には入れる。
        self.assertProblem(self.page("text\n<span>\n- a\n  <!--\n```lisp\nx\n```\n-->\n"), "comment")

    def test_a_tag_line_starts_an_html_block_unless_it_continues_a_paragraph(self):
        # Why: タグだけの行(種類7)は段落に割り込めない。ただし、段落と同じ入れ物の中のときだけで、
        # 項目や引用の外に出る行は新しい HTML のブロックを始める(GitHub の描画系で確かめた)。
        for body in ["text\n<span>\n- b\n\n    (car 1)\n", "text\n</span>\n- b\n\n    (car 1)\n",
                     "- a\n  <span>\n  - b\n\n      x\n",
                     # 表は空行で終わるので、その後の段落の文の後のタグだけの行は段落の続きである。
                     "| a |\n| - |\n\ntext\n<span>\n- b\n\n    (car 1)\n"]:
            with self.subTest(body=body):
                self.assertClean(self.page(body))
        for body in ["> a\n<span>\n- b\n\n    (car 1)\n", "- a\n  b\n<span>\n- c\n\n    (car 1)\n",
                     "- > a\n<span>\n- b\n\n    (car 1)\n", "- > a\n  b\n<span>\n- c\n\n    (car 1)\n",
                     "text\n<div>\n- b\n\n    (car 1)\n",
                     # 表の行の後は段落でないので、タグだけの行はブロックを始める(表かは見分けず、`|` で決める)。
                     "| a | b |\n| - | - |\n| 1 | 2 |\n<br>\n- note\n\n    (car 1)\n",
                     "| a |\n| - |\n<span>\n- b\n\n    (car 1)\n",
                     # 表は `|` の無い行も空行まで行として取り込む。
                     "| a | b |\n| - | - |\n| 1 | 2 |\nfoo\n<br>\n- note\n\n    (car 1)\n",
                     "- | a |\n  | - |\n  x\n  <br>\n  - b\n\n      (car 1)\n",
                     # `|` の無い1列の表(区切りの行に `:` を付けたもの)も表である。
                     "a\n:-:\nfoo\n<br>\n- b\n\n    (car 1)\n", "a\n-:\nfoo\n<br>\n- b\n\n    (car 1)\n",
                     "a\n:-: \nfoo\n<br>\n- b\n\n    (car 1)\n",
                     "- a\n  :-\n  x\n  <br>\n  - b\n\n      (car 1)\n"]:
            with self.subTest(body=body):
                self.assertProblem(self.page(body), "indented")
        # 0.31 の一覧の search で始まる行も、ブロックを始めると読む(GitHub では段落。断る側に倒す)。
        self.assertProblem(self.page("<search>x\n- a\n\n    (car 1)\n"), "tutorial/01.md:4:", "indented")

    def test_vertical_tab_and_form_feed_separate_the_parts_of_a_tag(self):
        # Why: タグの中の空白には \v と \f も入る(GitHub の描画系で確かめた)。行末の後ろの空白には入らない。
        for body in ["<span\vclass=x>\n- a\n\n    (car 1)\n", "<span class=x\f>\n- a\n\n    (car 1)\n",
                     "</span\v>\n- a\n\n    (car 1)\n", "<div\f>\n- a\n\n    (car 1)\n",
                     "<span a=b\vc=d>\n- a\n\n    (car 1)\n", "<div\fclass=x>y\n- a\n\n    (car 1)\n"]:
            with self.subTest(body=body):
                self.assertProblem(self.page(body), "tutorial/01.md:4:", "indented")
        # ブロックの要素の名前の後ろの \f も、段落に割り込む種類6の行にする。
        self.assertProblem(self.page("text\n<div\fclass=x>y\n- a\n\n    (car 1)\n"), "tutorial/01.md:5:", "indented")
        self.assertClean(self.page("<span>\v\n- a\n\n    (car 1)\n"))
        for body in ["<span>\f\n- a\n\n    (car 1)\n", "<span> \f \n- a\n\n    (car 1)\n"]:
            with self.subTest(body=body):
                self.assertProblem(self.page(body), "tutorial/01.md:4:", "indented")
        self.assertProblem(self.page("<script\f>\n</script>\n"), "HTML block")

    def test_lines_of_only_vertical_tab_or_form_feed_are_not_blank(self):
        # Why: CommonMark の空行は、空白とタブだけの行である。\f や \v だけの行は表の行や段落の文になり
        # (GitHub の描画系で確かめた)、表の後のタグだけの行は HTML のブロックを始める。
        for c in ["\f", "\v"]:
            with self.subTest(c=c):
                body = f"a | b\n--- | ---\n{c}\nfoo\n<br>\n- e\n\n    (car 1)\n"
                self.assertProblem(self.page(body), "tutorial/01.md:8:", "indented")
        # 項目の中の注釈は、\f だけの行で項目とともに終わる。
        self.assertProblem(self.page("- a\n  <!--\n\f\n```lisp\nx\n```\n-->\n"), "tutorial/01.md:3:", "comment")
        # HTML のブロックの中の注釈は、\v だけの行では終わらず、本当の空行で問題になる。
        problems = self.page("<div>\n<!--\n\v\n- a\n\n    (car 1)\n")
        self.assertProblem(problems, "tutorial/01.md:5:", "blank line")
        self.assertFalse(any(p.startswith("tutorial/01.md:3:") for p in problems), problems)
        # \r\n の改行の行も、空行は空行である(ページを読むときに改行がそろう)。
        self.assertProblem(self.page("text\r\n\r\n    (car 1)\r\n"), "tutorial/01.md:3:", "indented")

    def test_a_comment_that_starts_a_list_item_or_quote_hides_the_rest_of_its_line(self):
        # Why: 項目や引用の中身が `<!--` で始まれば、`-->` を含む行の終わりまでが HTML のブロックで、
        # その後ろのリンクは表示されない。
        for body in ["- <!-- note --> [p](k.md)\n", "> <!-- note --> [p](k.md)\n", "- > <!-- n --> [p](k.md)\n",
                     "1. - <!-- n --> [p](k.md)\n", ">   <!-- n --> [p](k.md)\n", "- x\n  <!-- n --> [p](k.md)\n"]:
            with self.subTest(body=body):
                self.assertFalse([p for p in self.page(body) if "k.md" in p])
        self.assertProblem(self.page("- a <!-- note --> [p](k.md)\n"), "k.md")
        # 引用の中の 1 以外の番号の行は段落の続きでありうるので、その後ろの注釈は行の途中の注釈と読み、リンクを数える。
        for body in ["> text\n> 2. <!-- x --> [p](k.md)\n", "> - a\n>   2. <!-- x --> [p](k.md)\n"]:
            with self.subTest(body=body):
                self.assertProblem(self.page(body), "k.md")
        self.assertProblem(self.page("- <!-- note --> <pre>(car 1)</pre>\n"), "<pre>")
        # 1 以外の番号の行も、段落の後でなければ項目で、その中身の注釈は HTML のブロックである。
        for body in ["2. <!-- x --> [p](k.md)\n", "- 2. <!-- x --> [p](k.md)\n", "- a\n  - 2. <!-- x --> [p](k.md)\n"]:
            with self.subTest(body=body):
                self.assertFalse([p for p in self.page(body) if "k.md" in p])
        self.assertProblem(self.page("2. <!-- n --> x\n   <span>\n   - b\n\n       (car 1)\n"), "indented")
        self.assertClean(self.page("2. <!-- x --> y\n   3. z\n"))
        # Why: 段落の後の 1 以外の番号の行で中身が注釈なら、項目か段落の続きかを検査は近似でしか追えず、どちらに
        # 読んでも見逃しが残るので、問題にする(リンクは数える)。
        for body, line in [("text\n2. <!-- x --> [p](k.md)\n", 2), ("1. a\n2. <!-- x --> [p](k.md)\n", 2),
                           ("- a\n2. <!-- x --> [p](k.md)\n", 2), ("- <div>\ntext\n2. <!-- x --> [p](k.md)\n", 3),
                           ("<div>\n- a\n\n  text\n2. <!-- x --> [p](k.md)\n", 5),
                           ("- a\n<div>\n\n  text\n2. <!-- y --> y\n3. <!-- x --> [p](k.md)\n", 5),
                           ("1. a\n2. <!-- n --> x\n   <br>\n   - b\n\n       (car 1)\n", 2),
                           ("1. Install\n2. <!-- TODO --> Build\nRun it.\n3. Done\n\n    (car 1)\n", 2),
                           ("1. a\n2. <!-- x --> y\n   3. z\n", 2)]:
            with self.subTest(body=body):
                problems = self.page(body)
                self.assertProblem(problems, f"tutorial/01.md:{line}:", "HTML comment")
                # 同じ行に、段落の直後の番号の行の問題を重ねて出さない。
                self.assertEqual(len([p for p in problems if p.startswith(f"tutorial/01.md:{line}: a line numbered")]), 1)
                if "k.md" in body:
                    self.assertProblem(problems, "k.md")
        # 重ねないのは段落の直後の番号の行の問題だけで、同じ行のほかの問題は残す。
        self.assertProblem(self.page("- a\n2.      <!-- x --> [p](k.md)\n"), "tutorial/01.md:2:", "indented")
        self.assertProblem(self.page("text\n2. <!-- x --> <pre>x</pre>\n"), "tutorial/01.md:2:", "<pre>")
        # 中身が注釈の項目や引用には段落が無いので、次の行は段落の続きでなく、タグだけの行はブロックを始めない。
        for body in ["- <!-- n --> x\ntext\n<span>\n- [p](k.md)\n", ">   <!-- n --> x\ntext\n<span>\n> [p](k.md)\n"]:
            with self.subTest(body=body):
                self.assertProblem(self.page(body), "k.md")
        self.assertClean(self.page("- <!-- n --> x\ntext\n<span>\n- a\n\n    (car 1)\n"))
        # 字下げの深い注釈はコードブロックで、中のリンクも表示されない。
        self.assertFalse([p for p in self.page("    <!-- x --> [p](k.md)\n") if "k.md" in p])

    def test_an_inline_comment_may_contain_two_hyphens(self):
        # Why: GitHub の描画系では、`--` を含んでも行の途中の注釈になり、中のリンクは表示されない。
        self.assertFalse([p for p in self.page("a <!-- x [p](k.md) -- y --> b\n") if "k.md" in p])
        self.assertProblem(self.page("a <!-- x -- y --> [p](k.md) b\n"), "k.md")

    def test_a_fence_inside_an_html_block_is_refused(self):
        # Why: HTML のブロックの中のフェンスは生の HTML として表示され、コードブロックにならない。
        problems = self.page("<div>\n```text\nx\n```\n- a\n\n    (car 1)\n")
        self.assertProblem(problems, "tutorial/01.md:2:", "HTML block")
        self.assertProblem(problems, "tutorial/01.md:7:", "indented")
        self.assertClean(self.page("<div>\n\n```text\nx\n```\n\n</div>\n"))

    def test_html_blocks_that_do_not_end_at_a_blank_line_are_refused(self):
        # Why: 閉じの印まで続く HTML のブロックは、空行を越えて行を生の HTML にする。追わずに断る。
        for body in ["<?x\n- a\n  ?>\n\n    (car 1)\n", "<!DOCTYPE html\n- a\n  >\n\n    (car 1)\n",
                     "<![CDATA[\n- a\n  ]]>\n\n    (car 1)\n", "<script>\n\n- a\n  </script>\n\n    (car 1)\n",
                     "<style>\n\n- a\n  </style>\n", "<textarea>\n</textarea>\n", "- <script>\n  </script>\n",
                     "<script\n</script>\n", "<script type=\"x\">\n</script>\n", "<SCRIPT>\n</SCRIPT>\n"]:
            with self.subTest(body=body):
                self.assertProblem(self.page(body), "tutorial/01.md:", "HTML block")
        self.assertClean(self.page("<scripts>\n\ntext\n"))

    def test_lazy_continuation_over_several_lines_and_inline_html(self):
        cases = [
            ("- a\nb\nc\n  <!--\n```lisp\nx\n```\n-->\n", "tutorial/01.md:5:"),
            ("- a\n  - b\n  c\n  d\n    <!--\n  [p](missing.md)\n    -->\n", "tutorial/01.md:6:"),
            ("- a\n<kbd>Ctrl</kbd> key\n  <!--\n```lisp\nx\n```\n-->\n", "tutorial/01.md:4:"),
            ("- `if` evaluates\n<test> first.\n  <!--\n```lisp\nx\n```\n-->\n", "tutorial/01.md:4:"),
            ("- a\nb\n\nfoo\n\n- c\nd\n  <!--\n```lisp\nx\n```\n-->\n", "tutorial/01.md:9:"),
        ]
        for body, place in cases:
            with self.subTest(body=body):
                self.assertProblem(self.page(body), place, "comment")

    def test_block_starts_end_the_lazily_open_items(self):
        # Why: 引用、見出し、区切り線、フェンスは段落の続きにならず、項目を閉じる。閉じた後の注釈は項目の外。
        for body in ["- a\nwrapped\n> q\n  <!--\n  x\n-->\n", "- a\nwrapped\n# H\n  <!--\n  x\n-->\n",
                     "- a\nwrapped\n***\n  <!--\n  x\n-->\n", "- a\nwrapped\n```text\nx\n```\n  <!--\n  x\n-->\n",
                     "- a\n  # H\nfoo\n  <!--\n  x\n-->\n"]:
            with self.subTest(body=body):
                self.assertClean(self.page(body))

    def test_lines_that_end_a_list_item_are_measured_from_the_outside(self):
        cases = [
            "- item text\n<details>\n<summary>More</summary>\n\n    (car 1)\n\n</details>\n",
            "- item text\n<div>\n\n    (car 1)\n\n</div>\n",
            "- # Title\nSome text.\n\n    (display 1)\n",
            "- item\n\n  ## Sub\ntext\n\n    (car 1)\n",
            "- item\n\n  | a | b |\n  |---|---|\n  | 1 | 2 |\nfoo\n\n    (car 1)\n",
            "- item text\nwrapped\n2. foo\n\n  bar\n\n     (car 1)\n",
            "- a\n> q\n\n    (car 1)\n",
            "- a\n# H\n\n    (car 1)\n",
            "- a\n***\n\n    (car 1)\n",
            "- item text\n  <!-- c -->\nfoo\n\n    (car 1)\n",
            "- item text\n<details>\n\n     <!--\n     (car 1)\n     -->\n",
        ]
        for body in cases:
            with self.subTest(body=body):
                self.assertProblem(self.page(body), "indented")

    def test_comment_blocks_by_indentation_and_tabs(self):
        self.assertProblem(self.page("   <!--\n[l](k.md)\n-->\n[m](m.md)\n"), "m.md")
        self.assertFalse([p for p in self.page("   <!--\n[l](k.md)\n-->\n") if "k.md" in p])
        self.assertClean(self.page("- a\n\n\t<!--\n\thidden\n\t-->\n"))
        self.assertClean(self.page("<!-- c -->\n10. x\n\n    more\n"))
        self.assertClean(self.page("text\n<!-- c -->\n10. x\n\n    more\n"))

    def test_the_raw_html_after_the_end_of_a_comment_block(self):
        self.assertProblem(self.page("<!--\nx\n--> <pre>(car 1)</pre>\n"), "<pre>")
        self.assertClean(self.page("<!-- a --> <!-- <pre> -->\n"))
        self.assertClean(self.page("<!--\nx\n--> <!-- <pre> -->\n"))
        self.assertProblem(self.page("<!-- a --> <!-- b\n[l](n.md)\n"), "tutorial/01.md:1:", "comment")

    def test_inline_comments_and_code_spans_are_read_from_the_left(self):
        # Why: 行の中では、先に始まるほうが勝つ。`<!-->` はそれだけで注釈になる。
        self.assertProblem(self.page("text <!--> [l](y.md) -->\n"), "y.md")
        self.assertProblem(self.page("text <!---> [l](w.md) -->\n"), "w.md")
        self.assertProblem(self.page("text `<!--` [l](x.md) `-->`\n"), "x.md")
        self.assertProblem(self.page("text <!-- `--> [l](z.md) ` -->\n"), "z.md")
        self.assertClean(self.page("text `<!--` and `-->`\n"))

    def test_blocks_inside_an_html_comment_are_not_shown_or_run(self):
        self.assertClean(self.page("<!--\n```scheme\n(car '())\n```\n    (car 1)\n-->\n"))

    def test_an_indented_line_in_a_nested_quote(self):
        self.rejected("text\n\n> >     (car 4)\n", "tutorial/01.md:3:", "indented")

    def test_an_indented_line_in_a_quote(self):
        self.rejected("text\n\n>     (car 4)\n", "tutorial/01.md:3:", "indented")

    def test_an_indented_line_after_a_list_ends(self):
        self.rejected("- a\n  - b\n\ntext\n\n    (car 1)\n", "tutorial/01.md:6:", "indented")

    def test_an_indented_line_deeper_than_its_list_item(self):
        self.rejected("- a\n\n      (car 1)\n", "tutorial/01.md:3:", "indented")

    def test_an_indented_closing_fence_closes_the_block_and_is_reported(self):
        problems = self.page("```text\nx\n  ```\n<pre>y</pre>\n```\n")
        self.assertProblem(problems, "tutorial/01.md:3:", "indented")
        self.assertProblem(problems, "tutorial/01.md:4:", "<pre>")

    def test_html_pre_and_code(self):
        self.rejected("<pre>(display \"x\")</pre>\n", "tutorial/01.md:1:", "<pre>")
        self.rejected("text <CODE>x</CODE>\n", "tutorial/01.md:1:", "<code>")

    def test_html_in_inline_code_is_text(self):
        self.assertClean(self.page('see `(string->list "<code>")` here\n'))

    def test_output_that_does_not_follow_a_scheme_block(self):
        self.rejected("```text\nx\n```\n\n```output\nx\n```\n", "tutorial/01.md:5:", "output")
        self.rejected("```scheme\n(display \"x\")\n```\n\ntext\n\n```output\nx\n```\n",
                      "tutorial/01.md:7:", "output")
        # \f だけの行は空行ではなく段落の文なので、間に挟むと出力のブロックは続かない。
        self.rejected("```scheme\n(display \"x\")\n```\n\f\n```output\nx\n```\n", "tutorial/01.md:5:", "output")

    def test_two_outputs_for_one_block(self):
        self.rejected("```scheme\n(display \"x\")\n```\n\n```output\nx\n```\n\n```output\nx\n```\n",
                      "tutorial/01.md:9:", "output")

    def test_attributes_in_the_wrong_place(self):
        self.rejected("```text fresh\nx\n```\n", "tutorial/01.md:1:", "fresh")
        self.rejected("```console file=a.txt\n$ true\n```\n", "tutorial/01.md:1:", "file=")
        self.rejected("```scheme file=../a.scm\n(newline)\n```\n", "tutorial/01.md:1:", "file=")
        self.rejected("```scheme other\n(newline)\n```\n", "tutorial/01.md:1:", "other")

    def test_a_file_block_takes_no_output(self):
        self.rejected("```scheme file=a.scm\n(newline)\n```\n\n```output\n\n```\n", "tutorial/01.md:5:", "output")

    def test_allowed_blocks_and_indentation_inside_fences_pass(self):
        self.assertClean(self.page('''
            ```text
                indented text is fine here
            ```

            ```mermaid
            flowchart LR
              a --> b
            ```

            - a list item
              - a nested item with two spaces
                - a third level
                  continued text
            1. a numbered item
               - nested under a number
            '''))


class ConsoleBlockTest(CheckerTestCase):
    def test_commands_run_with_the_files_of_the_page(self):
        self.assertClean(self.page('''
            ```scheme file=hello.scm
            (display "hello")
            (newline)
            (car '())
            ```

            ```text file=data.txt
            data
            ```

            ```console
            $ sucheme hello.scm
            hello
            error: hello.scm:3:1: car: expected a pair
            [exit 1]
            $ cat data.txt
            data
            $ echo line | sucheme hello.scm >/dev/null 2>&1; echo done
            done
            ```
            '''))

    def test_a_different_output_or_exit_code_is_reported(self):
        problems = self.page('''
            ```scheme file=a.scm
            (exit 2)
            ```

            ```console
            $ sucheme a.scm
            ```
            ''')
        self.assertProblem(problems, "tutorial/01.md:5:", "[exit 2]")

    def test_the_program_name_can_be_changed(self):
        self.add({"tutorial/01.md": "```scheme file=a.scm\n(display \"x\")\n```\n\n```console\n$ other a.scm\nx\n```\n",
                  "tutorial/README.md": "# Tutorial\n\n[c](01.md)\n"})
        self.assertEqual([p for p in self.check(name="other") if "01.md" in p], [])

    def test_a_file_block_that_no_command_uses_is_reported(self):
        problems = self.page('''
            ```scheme file=unused.scm
            (display "x"
            ```

            Run it with `sucheme unused.scm`.
            ''')
        self.assertProblem(problems, "tutorial/01.md:1:", "unused.scm", "not used")

    def test_a_file_name_inside_another_name_is_not_a_use(self):
        problems = self.page('''
            ```scheme file=a.scm
            (display "a")
            ```

            ```console
            $ sucheme data.scm; true
            ```
            ''')
        self.assertProblem(problems, "tutorial/01.md:1:", "a.scm", "not used")

    def test_a_file_used_through_a_path_or_a_redirection_is_a_use(self):
        self.assertClean(self.page('''
            ```scheme file=a.scm
            (read-line)
            ```

            ```text file=in.txt
            typed
            ```

            ```console
            $ sucheme ./a.scm <in.txt
            typed
            ```
            '''))

    def test_a_file_block_must_be_used_after_it_and_before_it_is_replaced(self):
        problems = self.page('''
            ```scheme file=a.scm
            (display "v1")
            ```

            ```console
            $ sucheme a.scm
            v1
            ```

            ```scheme file=a.scm
            (car '())
            ```

            ```scheme file=b.scm
            (display "b")
            ```
            ''')
        self.assertProblem(problems, "tutorial/01.md:10:", "a.scm", "not used")
        self.assertProblem(problems, "tutorial/01.md:14:", "b.scm", "not used")
        self.assertFalse([p for p in problems if "01.md:1:" in p], problems)
        problems = self.page("```scheme file=a.scm\n(display 1)\n```\n\n```scheme file=a.scm\n(display 2)\n```\n\n"
                             "```console\n$ sucheme a.scm\n2\n```\n")
        self.assertProblem(problems, "tutorial/01.md:1:", "a.scm", "not used")

    def test_shell_operators_next_to_a_file_name(self):
        for command in ["sucheme a.scm;true", "cat a.scm|sucheme", "sucheme a.scm>out", "sucheme a.scm 'oops",
                        "echo x#y; sucheme a.scm", "sucheme a.scm&&true"]:
            with self.subTest(command=command):
                self.assertIn("a.scm", check_manual._words(command))
        self.assertNotIn("a.scm", check_manual._words("sucheme b.scm # not a.scm"))
        # Why: 引用符の中の `#` は注釈ではない。注釈の中の引用符は、引用の始まりではない。
        for command in ["echo '#x' && sucheme a.scm", "printf \"#|c|#\\n\" >> a.scm; sucheme a.scm",
                        "echo \\#x; sucheme a.scm"]:
            with self.subTest(command=command):
                self.assertIn("a.scm", check_manual._words(command))
        self.assertNotIn("a.scm", check_manual._words("sucheme b.scm # don't run a.scm"))
        self.assertNotIn("a.scm", check_manual._words("sucheme b.scm;# a.scm"))
        self.assertNotIn("a.scm", check_manual._words("# a.scm"))
        self.assertNotIn("a.scm", check_manual._words("sucheme b.scm 'x\\' # a.scm"))
        self.assertNotIn("a.scm", check_manual._words("echo `echo b # a.scm`"))
        self.assertNotIn("a.scm", check_manual._words("echo `echo b # a.scm"))
        self.assertNotIn("a.scm", check_manual._words("echo `#x a.scm`"))
        # 閉じのバッククォートの後ろは同じ語の続きで、`#` は注釈を始めない。単引用符の中のバッククォートは文字。
        self.assertIn("b.scm", check_manual._words("printf '%s\\n' `echo x`#y b.scm"))
        # `$(...)` の閉じの後ろも同じ語の続きである(入れ子も数える)。
        for command in ["echo $(echo x)#y b.scm", "echo $(echo $(echo x))#y b.scm", "echo $((1+2))#y b.scm"]:
            with self.subTest(command=command):
                self.assertIn("b.scm", check_manual._words(command))
        self.assertNotIn("a.scm", check_manual._words("echo $(echo x) #y a.scm"))
        self.assertNotIn("a.scm", check_manual._words("echo 'x`a.scm'"))
        for command in ["echo \\ #x; sucheme a.scm", 'echo "a\\" #b"; sucheme a.scm',
                        # バッククォートのコマンド置換の中の注釈は、閉じのバッククォートで終わる。
                        "echo `echo b # x` a.scm", "echo `#x`a.scm", "cat `echo b.scm #c` a.scm",
                        "sucheme `echo a.scm`"]:
            with self.subTest(command=command):
                self.assertIn("a.scm", check_manual._words(command))

    def test_a_file_given_through_a_redirection_is_a_use(self):
        problems = self.page("```scheme file=b.scm\n(newline)\n```\n\n```console\n$ sucheme <b.scm >/dev/null 2>&1; true\n```\n")
        self.assertEqual([p for p in problems if "not used" in p], [])

    def test_only_the_first_error_line_is_moved_to_its_block(self):
        stderr = "note\nerror: prog.scm:1:2: a\nerror: prog.scm:2:3: b"
        self.assertEqual(check_manual.relocate_error(stderr, [(0, 5), (0, 6)]),
                         "note\nerror: 5:2: a\nerror: prog.scm:2:3: b")

    def test_an_unused_text_file_is_data(self):
        self.assertClean(self.page("```text file=notes.txt\nx\n```\n"))

    def test_the_command_can_have_the_same_name_as_the_wrapper(self):
        bin_dir = self.tmp / "installed"
        bin_dir.mkdir()
        exe = bin_dir / "sucheme"
        exe.write_text(f"#!/bin/sh\nexec {self.cmd} \"$@\"\n", encoding="utf-8")
        exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
        path = f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}"
        with mock.patch.dict(os.environ, {"PATH": path}):
            self.add({"tutorial/01.md": "```scheme file=a.scm\n(display \"x\")\n```\n\n```console\n$ sucheme a.scm\nx\n```\n",
                      "tutorial/README.md": "# Tutorial\n\n[c](01.md)\n"})
            problems = [p for p in self.check(cmd="sucheme", timeout=2) if "01.md" in p]
        self.assertEqual(problems, [])

    def test_a_command_that_cannot_start_is_reported(self):
        failed = check_manual.Run("", "", None, error="no shell")
        with mock.patch.object(check_manual, "execute", return_value=failed):
            problems = self.page("```console\n$ true\n```\n")
        self.assertProblem(problems, "tutorial/01.md:1:", "no shell")

    def test_a_console_block_must_start_with_a_command(self):
        problems = self.page("```console\nhello\n```\n")
        self.assertProblem(problems, "tutorial/01.md:1:", "$ ")


class ProgramTest(CheckerTestCase):
    def program(self, name, files, link=True):
        self.add(files)
        if link:
            readme = self.root / "programs/README.md"
            readme.write_text(readme.read_text(encoding="utf-8") + f"\n[{name}]({name}.scm)\n", encoding="utf-8")

    def test_a_program_and_its_output_pass(self):
        self.program("hello", {"programs/hello.scm": '(display "hello")\n(newline)\n',
                               "programs/hello.out": "hello\n"})
        self.assertClean(self.check())

    def test_arguments_input_files_and_exit_code(self):
        self.program("all", {
            "programs/all.scm": '(command-line)\n(read-line)\n(read-file "in.txt")\n(write-file "o.txt" "w")\n(read-file "o.txt")\n(exit 4)\n',
            "programs/all.args": "a\nb c\n",
            "programs/all.in": "typed\n",
            "programs/all.files/in.txt": "from a file\n",
            "programs/all.out": "all.scm a b c\ntyped\nfrom a file\nw[exit 4]\n",
        })
        self.assertClean(self.check())

    def test_stderr_is_compared_with_err(self):
        self.program("bad", {"programs/bad.scm": "(car '())\n", "programs/bad.out": "[exit 1]\n"})
        self.assertProblem(self.check(), "programs/bad.scm", "stderr", "car: expected a pair")
        self.add({"programs/bad.err": "error: bad.scm:1:1: car: expected a pair\n"})
        self.assertClean(self.check())

    def test_a_wrong_output_is_reported(self):
        self.program("p", {"programs/p.scm": '(display "x")\n', "programs/p.out": "y"})
        self.assertProblem(self.check(), "programs/p.scm", "stdout")

    def test_a_wrong_exit_code_is_reported(self):
        self.program("p", {"programs/p.scm": "(exit 2)\n", "programs/p.out": ""})
        self.assertProblem(self.check(), "programs/p.scm", "exit code 2", "expected 0")

    def test_a_program_that_does_not_finish_is_reported(self):
        self.program("p", {"programs/p.scm": "(sleep)\n", "programs/p.out": ""})
        self.assertProblem(self.check(timeout=1), "programs/p.scm", "timed out")

    def test_missing_and_orphan_files_are_reported(self):
        self.program("p", {"programs/p.scm": "(newline)\n"})
        self.add({"programs/q.args": "x\n", "programs/r.in": "", "programs/s.err": "", "programs/t.out": "",
                  "programs/u.files/a.txt": "", "programs/notes.txt": ""})
        problems = self.check()
        self.assertProblem(problems, "programs/p.scm", "no .out")
        for name in ("q.args", "r.in", "s.err", "t.out", "u.files", "notes.txt"):
            self.assertProblem(problems, f"programs/{name}")

    def test_a_program_not_linked_from_the_readme_is_reported(self):
        self.program("p", {"programs/p.scm": "(newline)\n", "programs/p.out": "\n"}, link=False)
        self.assertProblem(self.check(), "programs/p.scm", "README")

    def test_portable_only_skips_programs_that_need_the_host(self):
        self.program("a", {"programs/a.scm": "(command-line)\n", "programs/a.args": "x\n", "programs/a.out": "WRONG"})
        self.program("b", {"programs/b.scm": "(read-line)\n", "programs/b.in": "x\n", "programs/b.out": "WRONG"})
        self.program("c", {"programs/c.scm": '(read-file "f")\n', "programs/c.files/f": "x", "programs/c.out": "WRONG"})
        self.program("d", {"programs/d.scm": '(display "d")\n', "programs/d.out": "d"})
        self.assertEqual(len([p for p in self.check() if "programs/" in p]), 3)
        self.assertClean(self.check(programs_only=True, portable_only=True))
        self.program("e", {"programs/e.scm": '(display "e")\n', "programs/e.out": "WRONG"})
        problems = self.check(programs_only=True, portable_only=True)
        self.assertEqual(len(problems), 1, problems)
        self.assertProblem(problems, "programs/e.scm", "stdout")

    def test_programs_only_skips_the_pages(self):
        self.page("```lisp\nx\n```\n")
        self.program("p", {"programs/p.scm": '(display "p")\n', "programs/p.out": "p"})
        self.assertClean(self.check(programs_only=True))
        self.add({"programs/p.out": "WRONG"})
        problems = self.check(programs_only=True)
        self.assertEqual(len(problems), 1, problems)
        self.assertProblem(problems, "programs/p.scm", "stdout")

    def test_programs_only_with_no_program_run_is_a_problem(self):
        self.assertProblem(self.check(programs_only=True), "no program")
        self.program("a", {"programs/a.scm": "(command-line)\n", "programs/a.args": "x\n", "programs/a.out": "x"})
        self.assertProblem(self.check(programs_only=True, portable_only=True), "no program")

    def test_a_missing_manual_directory_is_a_problem(self):
        self.assertProblem(self.check(programs_only=True, root=self.tmp / "nowhere"), "nowhere")
        self.assertProblem(self.check(root=self.tmp / "nowhere"), "nowhere")

    def test_fewer_programs_than_the_minimum_is_a_problem(self):
        self.program("p", {"programs/p.scm": '(display "p")\n', "programs/p.out": "p"})
        self.assertClean(self.check(programs_only=True, min_programs=1))
        self.assertProblem(self.check(programs_only=True, min_programs=2), "1 program", "at least 2")

    def test_the_counts_of_programs_are_noted(self):
        self.program("p", {"programs/p.scm": '(display "p")\n', "programs/p.out": "p"})
        self.program("a", {"programs/a.scm": "(command-line)\n", "programs/a.args": "x\n", "programs/a.out": "x"})
        notes = []
        self.check(programs_only=True, portable_only=True, notes=notes)
        self.assertIn("programs: 1 run, 1 skipped", notes[0])

    def test_a_program_that_cannot_start_is_reported(self):
        self.program("p", {"programs/p.scm": '(display "p")\n', "programs/p.out": "p"})
        self.assertProblem(self.check(cmd=str(self.tmp / "no-such-command")), "programs/p.scm", "cannot run")

    def test_processes_left_by_a_program_are_stopped(self):
        flag = self.tmp / "spawned"
        self.program("p", {"programs/p.scm": f'(spawn "{flag}")\n', "programs/p.out": ""})
        self.assertClean(self.check(programs_only=True))
        time.sleep(1.0)
        self.assertFalse(flag.exists())

    def test_excluded_programs_need_a_reason_and_must_exist(self):
        self.program("a", {"programs/a.scm": '(display "a")\n', "programs/a.out": "WRONG"})
        exclude = self.tmp / "exclude.txt"
        exclude.write_text("# comment\na  uses the clock\n", encoding="utf-8")
        self.assertClean(self.check(exclude=exclude))
        self.program("b", {"programs/b.scm": '(display "b")\n', "programs/b.out": "WRONG"})
        problems = self.check(exclude=exclude)
        self.assertEqual(len(problems), 1, problems)
        self.assertProblem(problems, "programs/b.scm", "stdout")
        (self.root / "programs/b.scm").unlink()
        (self.root / "programs/b.out").unlink()
        exclude.write_text("a\n", encoding="utf-8")
        self.assertProblem(self.check(exclude=exclude), "exclude.txt:1:", "reason")
        exclude.write_text("zz  no such program\n", encoding="utf-8")
        self.assertProblem(self.check(exclude=exclude), "exclude.txt:1:", "zz")


class IndexTest(CheckerTestCase):
    def test_the_index_and_the_list_must_match_both_ways(self):
        self.add({"reference/scheme-foo.md": "| identifier |\n| --- |\n| `car` |\n| `cons` |\n"})
        problems = self.check()
        self.assertProblem(problems, "reference/scheme-foo.md", "cdr", "missing")
        self.assertProblem(problems, "reference/scheme-foo.md:4:", "cons", "not in")

    def test_fenced_rows_and_header_rows_are_not_entries(self):
        self.add({"reference/scheme-foo.md": '''
            | identifier |
            | --- |
            | `car` |
            | `cdr` |

            ```text
            | `zzz` |
            ```

            | `header` | note |
            | --- | --- |
            '''})
        self.assertClean(self.check())

    def test_rows_in_html_comments_are_not_entries(self):
        self.add({"reference/scheme-foo.md": "| identifier |\n| --- |\n| `car` |\n\n<!--\n| `cdr` | TODO |\n-->\n"})
        self.assertProblem(self.check(), "reference/scheme-foo.md", "cdr", "missing")

    def test_a_missing_page_and_an_unknown_page_are_reported(self):
        (self.root / "reference/scheme-foo.md").unlink()
        self.add({"reference/scheme-bar.md": "| x |\n| --- |\n| `y` |\n",
                  "reference/README.md": "# Reference\n\n[bar](scheme-bar.md)\n"})
        problems = self.check()
        self.assertProblem(problems, "reference/scheme-foo.md", "missing")
        self.assertProblem(problems, "reference/scheme-bar.md", "no identifier list")


class StructureTest(CheckerTestCase):
    def test_a_missing_part_is_reported(self):
        (self.root / "guide/README.md").unlink()
        self.assertProblem(self.check(), "guide/README.md", "missing")

    def test_a_page_that_nothing_links_to_is_reported(self):
        self.add({"guide/lost.md": "# Lost\n"})
        self.assertProblem(self.check(), "guide/lost.md", "reachable")

    def test_pages_that_only_link_to_each_other_or_themselves_are_reported(self):
        self.add({"guide/p.md": "[q](q.md)\n", "guide/q.md": "[p](p.md)\n", "guide/self.md": "[me](self.md)\n"})
        problems = self.check()
        for name in ("guide/p.md", "guide/q.md", "guide/self.md"):
            self.assertProblem(problems, name, "README.md")

    def test_links_in_html_comments_do_not_reach_pages(self):
        self.add({"guide/hidden.md": "# Hidden\n",
                  "guide/README.md": "# Guide\n\n<!-- [hidden](hidden.md) -->\n<!--\n[hidden](hidden.md)\n-->\n"})
        self.assertProblem(self.check(), "guide/hidden.md", "reachable")

    def test_a_link_to_a_directory_reaches_its_readme(self):
        self.add({"README.md": "# Manual\n\n[t](tutorial/) [g](guide) [r](reference/README.md) [p](programs/README.md)\n"})
        self.assertClean(self.check())

    def test_a_link_in_angle_brackets(self):
        self.add({"guide/my page.md": "# x\n", "guide/README.md": "# Guide\n\n[x](<my page.md>)\n"})
        self.assertClean(self.check())

    def test_a_broken_link_is_reported_and_others_are_ignored(self):
        problems = self.page('''
            [ok](../guide/README.md#install) [web](https://example.com) [top](#top) [mail](mailto:a@b)

            [broken](nowhere.md)

            ```text
            [in a fence](nowhere-else.md)
            ```

            `[inline](nowhere-inline.md)`
            ''')
        self.assertEqual(len(problems), 1, problems)
        self.assertProblem(problems, "tutorial/01.md:3:", "nowhere.md")

    def test_the_kit_layout_finds_the_identifier_lists_by_default(self):
        here = Path(check_manual.__file__).resolve().parent
        self.assertEqual(check_manual.default_identifiers(), here.parent / "acceptance" / "identifiers")


class MainTest(CheckerTestCase):
    def test_exit_status_and_report(self):
        argv = ["--cmd", self.cmd, "--identifiers", str(self.ids), str(self.root)]
        self.assertEqual(check_manual.main(argv), 0)
        self.page("```lisp\nx\n```\n")
        self.assertEqual(check_manual.main(argv), 1)

    def test_a_relative_command_is_made_absolute(self):
        old = os.getcwd()
        try:
            os.chdir(self.tmp)
            argv = ["--cmd", f"{sys.executable} fake.py", "--identifiers", str(self.ids), str(self.root)]
            self.page('```scheme\n(display "x")\n```\n\n```output\nx\n```\n')
            self.assertEqual(check_manual.main(argv), 0)
        finally:
            os.chdir(old)

    def test_a_bare_directory_name_is_not_a_path(self):
        # Why: `python3 -m sucheme` の `sucheme` はモジュールの名前で、同じ名前のフォルダがあっても
        # パスではない。`/` を含む語と、ふつうのファイルの名前だけを直す。
        old = os.getcwd()
        try:
            os.chdir(self.tmp)
            (Path(self.tmp) / "sucheme").mkdir()
            (Path(self.tmp) / "build" / "classes").mkdir(parents=True)
            (Path(self.tmp) / "main.py").write_text("")
            cmd = check_manual.resolve_command(["python3", "-m", "sucheme", "build/classes", "main.py"])
            dots = check_manual.resolve_command(["node", ".", ".."])
        finally:
            os.chdir(old)
        here = Path(self.tmp).resolve()
        self.assertEqual(cmd[1:], ["-m", "sucheme", str(here / "build" / "classes"), str(here / "main.py")])
        self.assertEqual(dots[1:], [str(here), str(here.parent)])


if __name__ == "__main__":
    unittest.main()
