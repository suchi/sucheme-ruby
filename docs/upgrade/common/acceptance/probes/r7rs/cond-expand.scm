;;; title: cond-expandとfeatures
;;; standard: r7rs
;;; expect: r7rs
;;; expect: listed
(display (cond-expand (r7rs 'r7rs) (else 'other)))
(newline)
(display (if (memq 'r7rs (features)) 'listed 'missing))
