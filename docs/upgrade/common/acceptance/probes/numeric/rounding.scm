;;; title: round(偶数丸め)・truncate・ceiling
;;; standard: r5rs
;;; expect: (y y y y y y)
(display (map (lambda (ok) (if ok 'y 'n))
              (list (= (round 2.5) 2)
                    (= (round 3.5) 4)
                    (= (round -2.5) -2)
                    (= (round 2.6) 3)
                    (= (truncate -4.7) -4)
                    (= (ceiling 4.1) 5))))
