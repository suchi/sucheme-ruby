"""Tests for run_acceptance.py: parsing, splitting the conformance suite, judging, and running."""
import json
import os
import shlex
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import ClassVar
from unittest import mock  # noqa: F401  unittest.mock を読み込む

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_acceptance as ra

HERE = Path(__file__).resolve().parent


class ProbeHeaderTest(unittest.TestCase):
    def test_header_fields_and_multiline_expect(self):
        p = ra.parse_probe(";;; title: T\n;;; standard: r7rs\n;;; expect: a\n;;; expect:  b\n(display 1)\n", "x/y")
        self.assertEqual((p.id, p.title, p.standard, p.kind, p.prelude), ("x/y", "T", "r7rs", "check", "r7rs"))
        self.assertEqual(p.expect, "a\n b")
        self.assertEqual(p.expect_exit, 0)

    def test_r5rs_probes_default_to_the_r5rs_prelude(self):
        p = ra.parse_probe(";;; standard: r5rs\n;;; expect: 1\n", "x")
        self.assertEqual(p.prelude, "r5rs")

    def test_a_check_probe_needs_an_expectation(self):
        with self.assertRaises(ValueError):
            ra.parse_probe(";;; standard: r7rs\n(display 1)\n", "x")

    def test_bad_header_values_are_rejected(self):
        for bad in (";;; standard: r6rs\n;;; expect: 1\n", ";;; standard: r7rs\n;;; kind: maybe\n;;; expect: 1\n"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ra.parse_probe(bad, "x")

    def test_every_bundled_probe_and_benchmark_parses(self):
        probes = ra.load_programs(HERE / "probes")
        benches = ra.load_programs(HERE / "bench")
        self.assertGreater(len(probes), 100)
        self.assertGreater(len(benches), 0)
        self.assertTrue(all(b.kind == "check" for b in benches))


class ProgramTest(unittest.TestCase):
    def test_programs_start_with_the_import_of_the_standard_libraries(self):
        self.assertTrue(ra.build_program("(display 1)", "r7rs").startswith("(import (scheme base)"))
        self.assertTrue(ra.build_program("(display 1)", "r5rs").startswith("(import (scheme r5rs))"))
        self.assertEqual(ra.build_program("(display 1)", "none"), "(display 1)")

    def test_without_the_prelude_the_body_is_given_as_is(self):
        # import 宣言に対応する前の、途中の進み具合を測るための形(合格の判定には使わない)。
        self.assertEqual(ra.build_program("(display 1)", "r7rs", prelude=False), "(display 1)")
        program = ra.section_program(ra.Section("A", ["(test 1 1)"]), prelude=False)
        self.assertFalse(program.lstrip().startswith("(import"))
        self.assertIn("(define-syntax test", program)

    def test_the_no_prelude_mode_is_reported_and_never_meets_the_criteria(self):
        with tempfile.TemporaryDirectory() as d:
            probes = Path(d) / "probes"
            probes.mkdir()
            (probes / "one.scm").write_text(";;; standard: r7rs\n;;; expect: 1\n(display 1)\n")
            out = Path(d) / "out.json"
            cmd = f'{sys.executable} -c "print(1)"'
            code = ra.main(["--cmd", cmd, "--no-prelude", "--json", str(out), "probes", "--dir", str(probes)])
            data = json.loads(out.read_text())
        self.assertEqual(data["summary"]["probes"]["pass"], 1)
        self.assertFalse(data["summary"]["probes"]["met"])
        self.assertTrue(data["no_prelude"])
        self.assertEqual(code, 1)

    def test_normalize_ignores_trailing_spaces_crs_and_blank_edges(self):
        self.assertEqual(ra.normalize("\n a  \r\nb\n\n"), " a\nb")

    def test_legal_spellings_of_the_same_character_compare_equal(self):
        # R7RS では #\x61 も #\a と同じ文字の合法な表記である。
        same = [("(#\\x61 #\\x41 #\\x62)", "(#\\a #\\A #\\b)"), ("#\\x20", "#\\space"),
                ("(#\\x7 #\\x0)", "(#\\alarm #\\null)"), ("#\\x3BB", "#\\λ")]
        for written, expected in same:
            self.assertEqual(ra.normalize(written), ra.normalize(expected), written)
        self.assertNotEqual(ra.normalize("#\\x62"), ra.normalize("#\\a"))
        # #\x の後ろに区切りがあれば、文字 x そのものである。
        self.assertEqual(ra.normalize("(#\\x #\\x78)"), "(#\\x #\\x)")
        # 文字列の中の \x61; は文字の表記ではない。
        self.assertEqual(ra.normalize('"a\\x61;"'), '"a\\x61;"')


class JudgeTest(unittest.TestCase):
    probe = ra.Probe("x", "x", "r7rs", "check", "r7rs", "1", 0, "")

    def run_(self, out="1", exit=0, **kw):
        return ra.Run(stdout=out, stderr="", exit=exit, timed_out=False, **kw)

    def test_statuses(self):
        self.assertEqual(ra.judge(self.probe, self.run_()), "pass")
        self.assertEqual(ra.judge(self.probe, self.run_("2")), "fail")
        self.assertEqual(ra.judge(self.probe, self.run_("1", 1)), "error")
        self.assertEqual(ra.judge(self.probe, self.run_("1", -11)), "crash")
        self.assertEqual(ra.judge(self.probe, ra.Run("", "", None, True)), "timeout")
        self.assertEqual(ra.judge(self.probe, self.run_(truncated=True)), "overflow")
        self.assertEqual(ra.judge(self.probe, self.run_(memory=True)), "memory")
        self.assertEqual(ra.judge(self.probe, ra.Run("", "", None, False, runner_error="no file")), "runner_error")

    def test_observe_probes_are_not_judged(self):
        p = ra.Probe("x", "x", "none", "observe", "r7rs", None, 0, "")
        self.assertEqual(ra.judge(p, self.run_("anything")), "observed")

    def test_identifier_programs(self):
        self.assertEqual(ra.identifier_program("car"), ("(display (procedure? car))", "#t"))
        body, expect = ra.identifier_program("when")
        self.assertIn("when", body)
        self.assertEqual(expect, "1")

    def test_syntax_error_passes_only_with_its_marker_on_stderr_and_a_failing_exit(self):
        ok = ra.Run("", "error: sx-err-7f3", 1, False)
        self.assertEqual(ra.judge_identifier("syntax-error", ok), "pass")
        self.assertEqual(ra.judge_identifier("syntax-error", ra.Run("", "", 0, False)), "fail")
        self.assertEqual(ra.judge_identifier("syntax-error", ra.Run("", "other", 1, False)), "error")

    def test_a_crash_after_the_marker_is_not_a_pass(self):
        # シグナルで落ちた処理系は、目印を書いた後でも合格にしない。
        self.assertEqual(ra.judge_identifier("syntax-error", ra.Run("", "error: sx-err-7f3", -6, False)), "crash")

    def test_identifier_imports_take_helpers_only_from_other_libraries(self):
        # 調べる名前は、調べるライブラリからだけ入る。補助の名前は only で必要なものだけ入れる。
        libs = ra.load_identifiers(ra.HERE / "identifiers")
        self.assertEqual(ra.identifier_imports("char", "char-upcase", "(display (procedure? char-upcase))", libs),
                         "(import (scheme char) (only (scheme base) procedure?) (only (scheme write) display))")
        self.assertEqual(ra.identifier_imports("base", "procedure?", "(display (procedure? procedure?))", libs),
                         "(import (scheme base) (only (scheme write) display))")
        self.assertEqual(ra.identifier_imports("write", "display", "(display (procedure? display))", libs),
                         "(import (scheme write) (only (scheme base) procedure?))")
        self.assertEqual(ra.identifier_imports("r5rs", "car", "(display (procedure? car))", libs),
                         "(import (scheme r5rs))")

    def test_identifier_imports_see_reader_abbreviations(self):
        libs = ra.load_identifiers(ra.HERE / "identifiers")
        self.assertEqual(ra.identifier_imports("lazy", "delay", "(display (force (delay `(a ,'b))))", libs),
                         "(import (scheme lazy) (only (scheme base) quasiquote quote unquote) (only (scheme write) display))")

    def test_bundled_identifier_lists(self):
        libs = ra.load_identifiers(HERE / "identifiers")
        self.assertIn("base", libs)
        self.assertIn("call-with-current-continuation", libs["base"])
        self.assertFalse(any(name.startswith(";") for names in libs.values() for name in names))


class SplitTest(unittest.TestCase):
    def test_top_level_forms_skip_comments_and_respect_strings_and_characters(self):
        text = ('; line comment with ( paren\n'
                '#| block #| nested |# ( |#\n'
                '(a "str ( \\" )" #\\( #\\) #\\;)\n'
                '#;(skipped datum)\n'
                '(b |sym ( bar|) \'c `(d ,e) #(1 2) #u8(1 2)\n')
        self.assertEqual(ra.split_forms(text),
                         ['(a "str ( \\" )" #\\( #\\) #\\;)', '(b |sym ( bar|)', "'c", "`(d ,e)",
                          "#(1 2)", "#u8(1 2)"])

    def test_an_unbalanced_file_is_an_error(self):
        with self.assertRaises(ValueError):
            ra.split_forms("(a (b)")

    def test_sections_are_the_children_of_the_outer_group(self):
        forms = ['(import (scheme base) (chibi test))', '(test-begin "R7RS")',
                 '(test-begin "A")', "(define x 1)", "(test 1 x)", "(test-end)",
                 '(test-begin "B")', '(test-begin "B.1")', "(test 2 2)", "(test-end)", "(test-end)",
                 "(test-end)"]
        sections = ra.sections(forms)
        self.assertEqual([s.name for s in sections], ["A", "B"])
        self.assertEqual(sections[0].forms, ['(test-begin "A")', "(define x 1)", "(test 1 x)", "(test-end)"])
        self.assertEqual(sections[1].forms[1], '(test-begin "B.1")')

    def test_the_bundled_suite_splits_into_its_sections(self):
        suite = (HERE / "vendor" / "r7rs-tests.scm").read_text(encoding="utf-8")
        names = [s.name for s in ra.sections(ra.split_forms(suite))]
        self.assertEqual(names[0], "4.1 Primitive expression types")
        self.assertIn("6.13 Input and output", names)
        self.assertEqual(len(names), len(set(names)))

    def test_the_bundled_suite_does_not_fix_the_label_numbers(self):
        # R7RS 2.4 はラベルの番号を決めていない。原本は 0 と 1 の番号だけを受け付ける。
        suite = (HERE / "vendor" / "r7rs-tests.scm").read_text(encoding="utf-8")
        original = [f for s in ra.sections(ra.split_forms(suite)) for f in s.forms]
        patched = [f for s in ra.suite_sections(suite) for f in s.forms]
        fixed = ("'(\"#0=(1 . #0#)\" \"#1=(1 . #1#)\")", "'(\"(#0=(1 2 3) #0#)\" \"(#1=(1 2 3) #1#)\")")
        for candidates in fixed:
            self.assertEqual(sum(candidates in f for f in original), 1)
            self.assertFalse(any(candidates in f for f in patched))
        self.assertEqual(len(patched), len(original))
        self.assertEqual(sum(f.startswith("(test ") for f in patched),
                         sum(f.startswith("(test ") for f in original))

    def test_a_suite_without_the_label_tests_is_refused(self):
        with self.assertRaises(ValueError):
            ra.suite_sections('(test-begin "R7RS")\n(test-begin "A")\n(test 1 1)\n(test-end)\n(test-end)')

    def test_a_suite_with_a_label_test_twice_is_refused(self):
        suite = (HERE / "vendor" / "r7rs-tests.scm").read_text(encoding="utf-8")
        for name, (original, _) in ra.LABEL_TESTS.items():
            with self.subTest(name=name):
                text = suite.replace(original, original + "\n" + original)
                with self.assertRaisesRegex(ValueError, f"for {name}$"):
                    ra.suite_sections(text)

    def test_each_label_test_name_matches_its_original(self):
        # 名前と原本の取り違えを、Scheme の実装なしでも見つける。
        cyclic, shared = ra.LABEL_TESTS["write-cyclic"], ra.LABEL_TESTS["write-shared"]
        self.assertIn("set-cdr!", cyclic[0])
        self.assertNotIn("write-shared", cyclic[0])
        self.assertIn("write-shared", shared[0])
        self.assertNotIn("set-cdr!", shared[0])
        for original, replacement in (cyclic, shared):
            self.assertEqual("set-cdr!" in original, "set-cdr!" in replacement)

    def test_a_missing_label_test_is_named_in_the_error(self):
        # 2つの原本は最初の行が同じなので、どちらが見つからないかを名前で示す。
        suite = (HERE / "vendor" / "r7rs-tests.scm").read_text(encoding="utf-8")
        for name, (original, _) in ra.LABEL_TESTS.items():
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, f"for {name}$"):
                ra.suite_sections(suite.replace(original, "(test 1 1)"))

    def test_the_bundled_suite_is_the_recorded_file(self):
        self.assertEqual(ra.sha256_file(HERE / "vendor" / "r7rs-tests.scm"), ra.SUITE_SHA256)

    def test_a_section_program_replaces_the_suite_import_with_the_shim(self):
        program = ra.section_program(ra.Section("A", ["(test 1 1)"]))
        self.assertNotIn("chibi", program)
        self.assertTrue(program.startswith("(import (scheme base)"))
        self.assertIn("(define-syntax test", program)
        self.assertTrue(program.rstrip().endswith("(kit-section-done)"))

    def test_a_section_program_is_balanced_and_imports_every_standard_library(self):
        forms = ra.split_forms(ra.section_program(ra.Section("A", ["(test 1 1)"])))
        self.assertEqual(forms[0], ra.PRELUDES["r7rs"][:-1] + " (scheme r5rs))")
        self.assertEqual(forms[-2:], ["(test 1 1)", "(kit-section-done)"])


class SectionOutputTest(unittest.TestCase):
    def test_counts_and_completion(self):
        out = "noise\n;;KIT pass (a)\n;;KIT fail (b)\n;;KIT error (c)\n;;KIT pass (d)\n;;KIT done\n"
        self.assertEqual(ra.parse_section_output(out),
                         {"pass": 2, "fail": 1, "error": 1, "done": True, "failures": ["fail (b)", "error (c)"]})

    def test_a_section_without_the_done_marker_did_not_complete(self):
        self.assertFalse(ra.parse_section_output(";;KIT pass (a)\n")["done"])

    def test_section_status(self):
        ok = ra.Run(";;KIT pass (a)\n;;KIT done\n", "", 0, False)
        self.assertEqual(ra.section_result(ok)["status"], "pass")
        bad = ra.Run(";;KIT fail (a)\n;;KIT done\n", "", 0, False)
        self.assertEqual(ra.section_result(bad)["status"], "fail")
        died = ra.Run(";;KIT pass (a)\n", "boom", 1, False)
        self.assertEqual(ra.section_result(died)["status"], "incomplete")
        slow = ra.Run(";;KIT pass (a)\n", "", None, True)
        self.assertEqual(ra.section_result(slow)["status"], "timeout")


class RunTest(unittest.TestCase):
    """Runs a fake implementation (a Python one-liner) through the command-line contract."""

    def fake(self, code):
        return [sys.executable, "-c", code]

    def test_execute_passes_the_program_path_and_collects_output(self):
        run = ra.execute(self.fake("import sys; print(open(sys.argv[1]).read().strip())"), "(display 1)")
        self.assertEqual((run.stdout.strip(), run.exit, run.timed_out), ("(display 1)", 0, False))

    def test_execute_times_out(self):
        run = ra.execute(self.fake("import time; time.sleep(5)"), "x", timeout=0.3)
        self.assertTrue(run.timed_out)

    def test_a_missing_command_is_a_runner_error(self):
        run = ra.execute(["/nonexistent/sucheme"], "x")
        self.assertIsNotNone(run.runner_error)

    def test_relative_paths_in_the_command_are_made_absolute(self):
        # Why: プログラムは一時ディレクトリで走らせるので、相対パスのままでは見つからない。
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "bin").mkdir()
            (Path(d) / "bin" / "sucheme").write_text("")
            (Path(d) / "main.js").write_text("")
            cmd = ra.resolve_command(["node", "bin/sucheme", "main.js", "--flag", "missing/x"], cwd=d)
        self.assertEqual(cmd, ["node", str(Path(d) / "bin" / "sucheme"), str(Path(d) / "main.js"),
                               "--flag", "missing/x"])

    def test_a_bare_directory_name_is_not_a_path(self):
        # Why: `python3 -m sucheme` の `sucheme` はモジュールの名前で、同じ名前のフォルダがあっても
        # パスではない。`/` を含む語と、ふつうのファイルの名前だけを直す。
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "sucheme").mkdir()
            (Path(d) / "build" / "classes").mkdir(parents=True)
            cmd = ra.resolve_command(["python3", "-m", "sucheme", "build/classes"], cwd=d)
            dots = ra.resolve_command(["node", ".", ".."], cwd=d)
        self.assertEqual(cmd, ["python3", "-m", "sucheme", str(Path(d) / "build" / "classes")])
        self.assertEqual(dots, ["node", str(Path(d).resolve()), str(Path(d).resolve().parent)])

    def test_a_relative_command_runs_from_the_temporary_directory(self):
        with tempfile.TemporaryDirectory() as d:
            script = Path(d) / "impl.py"
            script.write_text("import sys; open(sys.argv[1]); print(1)")
            out = Path(d) / "out.json"
            old = os.getcwd()
            try:
                os.chdir(d)
                (Path(d) / "probes" / "core").mkdir(parents=True)
                (Path(d) / "probes" / "core" / "one.scm").write_text(
                    ";;; standard: r7rs\n;;; expect: 1\n(display 1)\n")
                ra.main(["--cmd", f"{sys.executable} impl.py", "--no-prelude", "--json", str(out),
                        "probes", "--dir", "probes"])
            finally:
                os.chdir(old)
            data = json.loads(out.read_text())
        self.assertEqual(data["probes"]["core/one"]["status"], "pass", data)

    def test_probes_report_and_exit_code(self):
        with tempfile.TemporaryDirectory() as d:
            probes = Path(d) / "probes"
            (probes / "core").mkdir(parents=True)
            (probes / "core" / "one.scm").write_text(";;; standard: r7rs\n;;; expect: 1\n(display 1)\n")
            (probes / "core" / "two.scm").write_text(";;; standard: r7rs\n;;; expect: 2\n(display 2)\n")
            out = Path(d) / "out.json"
            # 偽の実装は、プログラムのどこかに"(display 1)"があれば1を、なければ何も出さない。
            cmd = f'{sys.executable} -c "import sys; print(1 if \'(display 1)\' in open(sys.argv[1]).read() else \'\')"'
            code = ra.main(["--cmd", cmd, "--json", str(out), "probes", "--dir", str(probes)])
            data = json.loads(out.read_text())
        self.assertEqual(code, 1)
        self.assertEqual(data["probes"]["core/one"]["status"], "pass")
        self.assertEqual(data["probes"]["core/two"]["status"], "fail")
        self.assertEqual(data["summary"]["probes"], {"pass": 1, "total": 2, "met": False})


class ReviewFindingsTest(unittest.TestCase):
    """Regression tests for the adversarial review of the runner."""

    def test_a_record_after_stray_output_on_the_same_line_is_counted(self):
        counts = ra.parse_section_output("junk;;KIT fail (x)\n;;KIT done\n")
        self.assertEqual((counts["fail"], counts["done"]), (1, True))

    def test_a_section_with_stderr_output_does_not_pass(self):
        run = ra.Run(";;KIT pass (a)\n;;KIT done\n", "error: prog.scm:4:3: car: bad", 0, False)
        result = ra.section_result(run)
        self.assertEqual(result["status"], "stderr")
        self.assertIn("car: bad", result["stderr"])

    def test_a_section_that_reports_no_test_does_not_pass(self):
        self.assertEqual(ra.section_result(ra.Run(";;KIT done\n", "", 0, False))["status"], "empty")

    def test_resource_kills_keep_their_names(self):
        self.assertEqual(ra.section_result(ra.Run("", "", None, False, truncated=True))["status"], "overflow")
        self.assertEqual(ra.section_result(ra.Run("", "", None, False, memory=True))["status"], "memory")

    def test_an_empty_directory_never_meets_the_criteria(self):
        with tempfile.TemporaryDirectory() as d:
            code = ra.main(["--cmd", "true", "probes", "--dir", str(Path(d) / "typo")])
            self.assertEqual(code, 1)
            code = ra.main(["--cmd", "true", "bench", "--dir", d, "--repeat", "1"])
            self.assertEqual(code, 1)

    def test_bench_repeat_must_be_positive(self):
        with self.assertRaises(SystemExit), unittest.mock.patch("sys.stderr"):
            ra.main(["--cmd", "true", "bench", "--repeat", "0"])

    def test_a_changed_suite_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            suite = Path(d) / "r7rs-tests.scm"
            suite.write_text("(test-begin \"R7RS\") (test-end)")
            with self.assertRaises(SystemExit):
                ra.run_r7rs(["true"], suite, 10)

    def test_a_grandchild_holding_stdout_does_not_outlive_the_program(self):
        t0 = time.monotonic()
        run = ra.execute(["sh", "-c", "sleep 30 & echo hi"], "x", timeout=20)
        self.assertLess(time.monotonic() - t0, 5)
        self.assertEqual((run.stdout.strip(), run.exit), ("hi", 0))

    def test_a_detached_grandchild_holding_stdout_is_cut_off_at_the_time_limit(self):
        # 別のセッションに移った孫は、プロセスグループごと止めても止まらない。待つのは制限時間まで。
        detach = (f"{sys.executable} -c \"import subprocess; "
                  f"subprocess.Popen(['sleep', '6'], start_new_session=True); print('hi')\"")
        t0 = time.monotonic()
        run = ra.execute(["sh", "-c", detach], "x", timeout=1)
        self.assertLess(time.monotonic() - t0, 1 + ra.READ_GRACE + 1)
        self.assertEqual((run.stdout.strip(), run.timed_out, run.exit), ("hi", True, None))

    @unittest.skipUnless(Path("/proc/self/fd").exists(), "needs /proc")
    def test_a_cut_off_run_leaves_no_reader_or_pipe_behind(self):
        # 打ち切った後も読み取りのスレッドやパイプが残ると、繰り返すうちに資源が尽きる。
        detach = (f"{sys.executable} -c \"import subprocess; "
                  f"subprocess.Popen(['sleep', '6'], start_new_session=True); print('hi')\"")
        threads, fds = threading.active_count(), len(os.listdir("/proc/self/fd"))
        run = ra.execute(["sh", "-c", detach], "x", timeout=1)
        self.assertTrue(run.timed_out)
        self.assertEqual((threading.active_count(), len(os.listdir("/proc/self/fd"))), (threads, fds))

    @unittest.skipUnless(Path("/proc/self/status").exists(), "needs /proc")
    def test_the_memory_limit_covers_a_wrapped_command(self):
        alloc = f"{sys.executable} -c 'import time; b = bytearray(300 * 1024 * 1024); time.sleep(5)'"
        run = ra.execute(["sh", "-c", f"{alloc}; true"], "x", timeout=20, memory_limit=100 * 1024 * 1024)
        self.assertTrue(run.memory)

    def test_square_brackets_datum_labels_and_directives(self):
        self.assertEqual(ra.split_forms("(let ([x 1]) x) [a b]"), ["(let ([x 1]) x)", "[a b]"])
        self.assertEqual(ra.split_forms("#0=(a . #0#) (b)"), ["#0=(a . #0#)", "(b)"])

    def test_a_stray_form_between_sections_is_an_error(self):
        forms = ['(test-begin "R7RS")', '(test-begin "A")', "(test 1 1)", "(test-end)",
                 "(define x 1)", "(test-end)"]
        with self.assertRaises(ValueError):
            ra.sections(forms)

    def test_syntax_error_is_checked_at_expansion_time(self):
        body, _ = ra.identifier_program("syntax-error")
        self.assertIn("(if #f (m))", body)

    def test_include_ci_reads_a_file_that_needs_case_folding(self):
        body, _ = ra.identifier_program("include-ci")
        name = ra.INCLUDED_CI_FILE[0]
        self.assertIn(name, body)
        self.assertNotEqual(ra.INCLUDED_CI_FILE[1], ra.INCLUDED_CI_FILE[1].lower())
        cmd = [sys.executable, "-c", "import os, sys; print(sorted(os.listdir(os.path.dirname(sys.argv[1]))))"]
        self.assertIn(name, ra.execute(cmd, "x").stdout)

    def test_the_timeout_option_is_used_as_given(self):
        seen = []
        with unittest.mock.patch.object(ra, "run_r7rs", side_effect=lambda cmd, suite, timeout, prelude: (
                seen.append(timeout), ({}, {"met": True}))[1]), unittest.mock.patch("sys.stdout"):
            ra.main(["--cmd", "true", "--timeout", "7", "r7rs"])
            ra.main(["--cmd", "true", "r7rs"])
        self.assertEqual(seen, [7.0, ra.SUITE_TIMEOUTS["r7rs"]])


class BaselineTest(unittest.TestCase):
    """The regression gate used in CI until every criterion is met."""

    BASE: ClassVar[dict] = {
        "probes": {"core/a": {"status": "pass"}, "core/b": {"status": "fail"}},
        "identifiers": {"base": {"car": "pass", "cdr": "error"}},
        "r7rs": {"6.1 Eq": {"status": "fail", "pass": 10, "failures": ["fail (x)"]},
                 "6.2 Num": {"status": "pass", "pass": 5, "failures": []},
                 "6.3 Bool": {"status": "incomplete", "pass": 3, "failures": []}},
        "no_prelude": True,
    }

    def detail(self, **changes):
        d = json.loads(json.dumps(self.BASE))
        d.pop("no_prelude")
        d.update(changes)
        return d

    def check(self, now, base=None):
        return ra.regressions(self.BASE if base is None else base, now)

    def test_no_change_and_improvements_are_not_regressions(self):
        self.assertEqual(self.check(self.detail()), [])
        now = self.detail(probes={"core/a": {"status": "pass"}, "core/b": {"status": "pass"}},
                          r7rs={"6.1 Eq": {"status": "pass", "pass": 11, "failures": []},
                                "6.2 Num": {"status": "pass", "pass": 5, "failures": []},
                                "6.3 Bool": {"status": "fail", "pass": 4, "failures": ["error (y)"]}})
        self.assertEqual(self.check(now), [])

    def test_a_lost_probe(self):
        now = self.detail(probes={"core/a": {"status": "error"}, "core/b": {"status": "fail"}})
        self.assertEqual(self.check(now), ["probes/core/a: error"])

    def test_a_missing_probe(self):
        self.assertEqual(self.check(self.detail(probes={"core/b": {"status": "fail"}})), ["probes/core/a: missing"])

    def test_a_lost_identifier(self):
        now = self.detail(identifiers={"base": {"car": "fail", "cdr": "error"}})
        self.assertEqual(self.check(now), ["identifiers/base/car: fail"])

    def test_a_missing_identifier(self):
        now = self.detail(identifiers={"base": {"cdr": "error"}})
        self.assertEqual(self.check(now), ["identifiers/base/car: missing"])

    def test_fewer_passing_tests_in_a_section(self):
        r7rs = self.detail()["r7rs"]
        r7rs["6.1 Eq"]["pass"] = 9
        self.assertEqual(self.check(self.detail(r7rs=r7rs)), ["r7rs/6.1 Eq: 10 -> 9 tests pass"])

    def test_a_section_that_stops_passing(self):
        r7rs = self.detail()["r7rs"]
        r7rs["6.2 Num"]["status"] = "stderr"
        self.assertEqual(self.check(self.detail(r7rs=r7rs)), ["r7rs/6.2 Num: pass -> stderr"])

    def test_a_missing_section(self):
        r7rs = self.detail()["r7rs"]
        del r7rs["6.2 Num"]
        self.assertEqual(self.check(self.detail(r7rs=r7rs)), ["r7rs/6.2 Num: pass -> missing"])

    def test_a_missing_section_that_had_passing_tests(self):
        r7rs = self.detail()["r7rs"]
        del r7rs["6.3 Bool"]
        self.assertEqual(self.check(self.detail(r7rs=r7rs)), ["r7rs/6.3 Bool: 3 -> 0 tests pass"])

    def test_failure_names_are_not_compared(self):
        # Why: 失敗の名前は実装自身の write と状態の語で決まり、後退していなくても変わる。
        r7rs = self.detail()["r7rs"]
        r7rs["6.1 Eq"]["failures"] = ["error (x)", "fail (y)"]
        self.assertEqual(self.check(self.detail(r7rs=r7rs)), [])

    def test_a_suite_without_a_baseline(self):
        base = {"probes": self.BASE["probes"], "no_prelude": True}
        self.assertEqual(self.check(self.detail(), base=base),
                         ["identifiers: no baseline for this suite", "r7rs: no baseline for this suite"])

    def test_records_of_different_modes_are_compared_item_by_item(self):
        # import 宣言に対応する PR は、前置きなしで取った基準値と、前置きつきの結果を比べる。
        r7rs = {name: {"status": "incomplete", "pass": 0, "failures": []} for name in self.BASE["r7rs"]}
        found = self.check(self.detail(r7rs=r7rs))
        self.assertEqual(found, ["r7rs/6.1 Eq: 10 -> 0 tests pass", "r7rs/6.2 Num: pass -> incomplete",
                                 "r7rs/6.3 Bool: 3 -> 0 tests pass"])

    def test_a_baseline_with_nothing_passing_cannot_guard(self):
        base = {"probes": {"core/a": {"status": "error"}}, "no_prelude": False}
        self.assertEqual(self.check({"probes": {"core/a": {"status": "error"}}}, base=base),
                         ["baseline: nothing passed in the baseline, so nothing is guarded"])

    def test_a_missing_suite_is_reported_alone(self):
        base = {"probes": {"core/a": {"status": "fail"}}}
        now = {"probes": {"core/a": {"status": "fail"}}, "identifiers": {}}
        self.assertEqual(self.check(now, base=base), ["identifiers: no baseline for this suite"])

    def test_a_suite_that_is_not_a_table(self):
        self.assertEqual(self.check(self.detail(), base={**self.BASE, "probes": [1]}),
                         ["probes: the baseline for this suite is not readable"])

    def test_passes_in_any_suite_count_as_guarded(self):
        only_ids = {"identifiers": {"base": {"car": "pass"}}}
        self.assertEqual(self.check({"identifiers": {"base": {"car": "pass"}}}, base=only_ids), [])
        only_r7rs = {"r7rs": {"6.1 Eq": {"status": "fail", "pass": 2, "failures": []}}}
        self.assertEqual(self.check({"r7rs": {"6.1 Eq": {"status": "fail", "pass": 2, "failures": []}}},
                                    base=only_r7rs), [])

    def test_main_rejects_a_baseline_that_is_not_a_result_file(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaises(SystemExit):
            base = Path(d) / "base.json"
            base.write_text("[1, 2]")
            ra.main(["--cmd", "x", "--baseline", str(base), "probes"])

    def _probes(self, d):
        probes = Path(d) / "probes"
        (probes / "core").mkdir(parents=True)
        (probes / "core" / "one.scm").write_text(";;; standard: r7rs\n;;; expect: 1\n(display 1)\n")
        (probes / "core" / "two.scm").write_text(";;; standard: r7rs\n;;; expect: 2\n(display 2)\n")
        return str(probes)

    def test_main_exits_by_regressions_when_a_baseline_is_given(self):
        with tempfile.TemporaryDirectory() as d:
            probes = self._probes(d)
            cmd = f'{sys.executable} -c "print(1)"'
            base = str(Path(d) / "base.json")
            self.assertEqual(ra.main(["--cmd", cmd, "--no-prelude", "--json", base, "probes", "--dir", probes]), 1)
            self.assertEqual(ra.main(["--cmd", cmd, "--no-prelude", "--baseline", base,
                                      "probes", "--dir", probes]), 0)
            worse = f'{sys.executable} -c "print(0)"'
            self.assertEqual(ra.main(["--cmd", worse, "--no-prelude", "--baseline", base,
                                      "probes", "--dir", probes]), 1)
            # 前置きなしで取った基準値と、前置きつきの結果を比べられる(import 宣言に対応する PR の形)。
            self.assertEqual(ra.main(["--cmd", cmd, "--baseline", base, "probes", "--dir", probes]), 0)
            self.assertEqual(ra.main(["--cmd", worse, "--baseline", base, "probes", "--dir", probes]), 1)

    def test_main_refuses_the_same_file_for_json_and_baseline(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d) / "base.json"
            base.write_text(json.dumps(self.BASE))
            with self.assertRaises(SystemExit):
                ra.main(["--cmd", "x", "--json", str(base), "--baseline", str(base), "probes"])

    def test_main_refuses_a_baseline_for_bench(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d) / "base.json"
            base.write_text(json.dumps(self.BASE))
            with self.assertRaises(SystemExit):
                ra.main(["--cmd", "x", "--baseline", str(base), "bench"])

    def test_main_reads_the_baseline_before_running(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaises(SystemExit):
            ra.main(["--cmd", "/nonexistent/x", "--baseline", str(Path(d) / "none.json"), "probes"])


@unittest.skipUnless(os.environ.get("ACCEPTANCE_SCHEME_CMD"), "set ACCEPTANCE_SCHEME_CMD to a conforming Scheme")
class ShimWithSchemeTest(unittest.TestCase):
    """Runs the test shim on a real Scheme to pin its verdicts."""

    def verdicts(self, *forms):
        cmd = shlex.split(os.environ["ACCEPTANCE_SCHEME_CMD"])
        run = ra.execute(cmd, ra.section_program(ra.Section("A", list(forms))))
        counts = ra.parse_section_output(run.stdout)
        return counts["pass"], counts["fail"], counts["error"], counts["done"]

    def test_pass_fail_and_error(self):
        self.assertEqual(self.verdicts("(test 1 1)", "(test 1 2)", "(test 1 (car 5))"), (1, 1, 1, True))

    def test_error_values_assert_and_inexact(self):
        self.assertEqual(self.verdicts("(test-error (car 5))", "(test-error 1)",
                                       "(test-values (values 1 2) (values 1 2))",
                                       "(test-values (values 1 2) (values 1 3))",
                                       '(test-assert "n" #t)', "(test-assert #f)",
                                       "(test 1.0 1.000001)", "(test 1.0 1.1)"),
                         (4, 4, 0, True))

    def test_nan_matches_nan(self):
        self.assertEqual(self.verdicts("(test +nan.0 (/ 0. 0.))", "(test +nan.0 1.0)"), (1, 1, 0, True))

    def test_stray_output_does_not_hide_a_record(self):
        self.assertEqual(self.verdicts('(test "y" (begin (display "junk") "x"))'), (0, 1, 0, True))

    def test_the_label_tests_accept_any_label_number(self):
        # 実装の印字の代わりに、別の番号のラベルの文字列を読み戻させる。
        cyclic, shared = (ra.LABEL_TESTS[name][1] for name in ("write-cyclic", "write-shared"))

        def printed(form, text):
            return form.replace("(get-output-string out)", '"' + text.replace('"', '\\"') + '"')

        good = [printed(cyclic, "#7=(1 . #7#)"), printed(cyclic, " #7=( 1 . #7# ) "),
                printed(shared, "(#3=(1 2 3) #3#)"), cyclic, shared]
        bad = [printed(cyclic, "(1 1 1)"), printed(cyclic, "#0=(2 . #0#)"),
               printed(cyclic, "#0=(1 1 . #0#)"), printed(cyclic, "#0=(1 . #0#) junk"),
               printed(cyclic, "#0=(1 . #0#)#0=(1 . #0#)"),
               printed(shared, "((1 2 3) (1 2 3))"), printed(shared, "(#0=(1 2 4) #0#)"),
               printed(shared, "(#0=(1 2 3) #0# #0#)"), printed(shared, "(#0=(1 2 3) #0#) )")]
        self.assertEqual(self.verdicts(*good), (len(good), 0, 0, True))
        for form in bad:
            with self.subTest(form=form):
                passed, failed, errors, _ = self.verdicts(form)
                # 末尾の ")" は読み取りの誤りになるので、不合格と誤りのどちらかで落ちればよい。
                self.assertEqual((passed, failed + errors), (0, 1))


if __name__ == "__main__":
    unittest.main()
