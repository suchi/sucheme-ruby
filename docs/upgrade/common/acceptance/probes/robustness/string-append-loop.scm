;;; title: 文字列の連結を1万回繰り返す
;;; standard: none
;;; expect: 10000
(let loop ((i 0) (s ""))
  (if (= i 10000)
      (display (string-length s))
      (loop (+ i 1) (string-append s "x"))))
