;;; title: delay-forceによる反復的な強制(10万段)
;;; standard: r7rs
;;; expect: (done 5 #t)
(define (loop n) (delay-force (if (= n 0) (delay 'done) (loop (- n 1)))))
(display (list (force (loop 100000)) (force (make-promise 5)) (promise? (delay 1))))
