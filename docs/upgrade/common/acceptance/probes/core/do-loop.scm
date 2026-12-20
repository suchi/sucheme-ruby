;;; title: do構文
;;; standard: r5rs
;;; expect: #(0 1 2 3 4)
(display (do ((vec (make-vector 5)) (i 0 (+ i 1)))
             ((= i 5) vec)
           (vector-set! vec i i)))
