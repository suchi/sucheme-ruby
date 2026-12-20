;;; title: evalとenvironment
;;; standard: r7rs
;;; expect: 6
(display (eval '(* 2 3) (environment '(scheme base))))
