;;; title: 素朴な再帰によるフィボナッチ数 (fib 25)
;;; standard: none
;;; expect: 75025
(define (fib n) (if (< n 2) n (+ (fib (- n 1)) (fib (- n 2)))))
(display (fib 25))
