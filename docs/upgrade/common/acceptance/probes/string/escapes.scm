;;; title: 文字列のエスケープ
;;; standard: r7rs
;;; expect: "a\\b\"c"
;;; expect: xAy
(write "a\\b\"c")
(newline)
(display "x\x41;y")
