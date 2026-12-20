;;; title: let・let*・letrec・名前付きlet
;;; standard: r5rs
;;; expect: (3 2 #t 55)
(display
 (list (let ((x 1) (y 2)) (+ x y))
       (let* ((x 1) (y (+ x 1))) (* x y))
       (letrec ((ev? (lambda (n) (if (= n 0) #t (od? (- n 1)))))
                (od? (lambda (n) (if (= n 0) #f (ev? (- n 1))))))
         (ev? 10))
       (let loop ((i 0) (acc 0))
         (if (> i 10) acc (loop (+ i 1) (+ acc i))))))
