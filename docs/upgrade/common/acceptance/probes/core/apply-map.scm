;;; title: apply・複数リストのmap・for-each
;;; standard: r5rs
;;; expect: (10 (11 22 33) (1 4 9))
;;; expect: 1122
(display (list (apply + 1 2 '(3 4))
               (map + '(1 2 3) '(10 20 30))
               (map (lambda (x) (* x x)) '(1 2 3))))
(newline)
(for-each (lambda (x y) (display (+ x y))) '(1 2) '(10 20))
