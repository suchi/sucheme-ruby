;;; title: 多倍長整数
;;; standard: none
;;; expect: 265252859812191058636308480000000
;;; expect: 9999999999800000000001
;;; expect: 1267650600228229401496703205376
(define (fact n) (if (= n 0) 1 (* n (fact (- n 1)))))
(display (fact 30))
(newline)
(display (* 99999999999 99999999999))
(newline)
(display (expt 2 100))
