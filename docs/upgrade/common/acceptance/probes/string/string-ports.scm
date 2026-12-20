;;; title: 文字列ポートへの書き込みと読み取り
;;; standard: r7rs
;;; expect: abc "x"
;;; expect: (1 2 . 3)
(define p (open-output-string))
(write 'abc p)
(display " " p)
(write "x" p)
(display (get-output-string p))
(newline)
(write (read (open-input-string "(1 2 . 3)")))
