;;; title: call/ccの別名
;;; standard: r7rs
;;; expect: 42
(display (call/cc (lambda (k) (+ 1 (k 42)))))
