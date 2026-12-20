;;; title: peek-charとread-charとEOF
;;; standard: r7rs
;;; expect: (#\a #\a #\b #t)
(define p (open-input-string "ab"))
(let* ((a (peek-char p)) (b (read-char p)) (c (read-char p)) (d (read-char p)))
  (write (list a b c (eof-object? d))))
