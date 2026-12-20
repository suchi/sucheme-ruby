;;; title: 多倍長整数の除算・gcd・eqv?
;;; standard: none
;;; expect: (142857142857142857142857142857 1 1125899906842624 #t)
(display (list (quotient (expt 10 30) 7)
               (remainder (expt 10 30) 7)
               (gcd (expt 2 100) (expt 6 50))
               (eqv? (expt 10 20) (expt 10 20))))
