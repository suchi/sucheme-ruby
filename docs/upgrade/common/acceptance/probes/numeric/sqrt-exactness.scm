;;; title: sqrtの結果の正確性
;;; standard: r7rs
;;; kind: observe
(write (list (sqrt 16) (exact? (sqrt 16)) (sqrt 2.25) (sqrt -4)))
