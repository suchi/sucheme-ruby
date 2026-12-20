;;; title: string-map・vector-map・string-for-each
;;; standard: r7rs
;;; expect: ("ABC" #(11 22) (#\b #\a))
(write (list (string-map char-upcase "abc")
             (vector-map + #(1 2) #(10 20))
             (let ((acc '()))
               (string-for-each (lambda (c) (set! acc (cons c acc))) "ab")
               acc)))
