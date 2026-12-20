;;; title: R7RSで増えたベクタ手続き
;;; standard: r7rs
;;; expect: (#(1 2 3) #(2 3) #(a b 3 4) "ab" #(#\a #\b) #(0 9 9))
(write (list (vector-append #(1) #(2 3))
             (vector-copy #(1 2 3) 1)
             (let ((v (vector 1 2 3 4))) (vector-copy! v 0 #(a b)) v)
             (vector->string #(#\a #\b))
             (string->vector "ab")
             (let ((v (make-vector 3 0))) (vector-fill! v 9 1) v)))
