;;; title: evalとscheme-report-environment
;;; standard: r5rs
;;; prelude: r5rs
;;; expect: 6
(display (eval '(* 2 3) (scheme-report-environment 5)))
