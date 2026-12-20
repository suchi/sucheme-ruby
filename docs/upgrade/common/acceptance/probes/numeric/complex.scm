;;; title: 複素数(値を = で確かめ、正確か不正確か、印字の形は問わない)
;;; standard: r7rs
;;; expect: (#t #t #t #t #t)
(define z (make-rectangular 1 2))
(display (list (= (* (sqrt -1) (sqrt -1)) -1)
               (not (real? z))
               (= (real-part z) 1)
               (= (imag-part z) 2)
               (= (magnitude 3+4i) 5)))
