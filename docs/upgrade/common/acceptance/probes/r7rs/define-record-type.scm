;;; title: define-record-type
;;; standard: r7rs
;;; expect: (5 2 #t #f)
(define-record-type point (make-point x y) point? (x point-x set-point-x!) (y point-y))
(define p (make-point 1 2))
(set-point-x! p 5)
(display (list (point-x p) (point-y p) (point? p) (point? 5)))
