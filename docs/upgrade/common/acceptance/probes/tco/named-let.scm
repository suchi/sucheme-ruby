;;; title: 名前付きletのループ(100万回)
;;; standard: r5rs
;;; expect: done
(display (let loop ((i 0)) (if (= i 1000000) 'done (loop (+ i 1)))))
