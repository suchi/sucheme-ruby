;;; title: quotient・remainder・moduloの符号
;;; standard: r5rs
;;; expect: (-3 -1 1 -1 6 12)
(display (list (quotient -7 2) (remainder -7 2) (modulo -7 2) (modulo 7 -2) (gcd 12 18) (lcm 4 6)))
