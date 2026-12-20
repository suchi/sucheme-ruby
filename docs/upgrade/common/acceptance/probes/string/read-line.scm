;;; title: read-lineとread-string
;;; standard: r7rs
;;; expect: ("line1" "lin" "e2")
(define p (open-input-string "line1\nline2"))
(let* ((a (read-line p)) (b (read-string 3 p)) (c (read-line p)))
  (write (list a b c)))
