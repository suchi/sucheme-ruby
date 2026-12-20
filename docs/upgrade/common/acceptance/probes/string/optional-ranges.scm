;;; title: string->list等の範囲引数
;;; standard: r7rs
;;; expect: ((#\e #\l) "llo" "he" (2 3))
(write (list (string->list "hello" 1 3) (string-copy "hello" 2) (substring "hello" 0 2) (vector->list #(1 2 3) 1)))
