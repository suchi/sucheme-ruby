;;; title: 10万文字の文字列の生成とstring-refによる走査
;;; standard: none
;;; expect: 3847
(define (make-str n)
  (let loop ((i 0) (acc '()))
    (if (= i n)
        (list->string acc)
        (loop (+ i 1) (cons (integer->char (+ 97 (modulo i 26))) acc)))))
(define (count-char s c)
  (let loop ((i 0) (n 0))
    (if (= i (string-length s))
        n
        (loop (+ i 1) (if (char=? (string-ref s i) c) (+ n 1) n)))))
(display (count-char (make-str 100000) #\a))
