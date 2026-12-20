;;; title: 相互末尾再帰(10万回)
;;; standard: r5rs
;;; expect: #f
(define (my-even? n) (if (= n 0) #t (my-odd? (- n 1))))
(define (my-odd? n) (if (= n 0) #f (my-even? (- n 1))))
(display (my-even? 100001))
