;;; title: let・let*の本体での末尾呼び出し(30万回)
;;; standard: r5rs
;;; expect: done
(define (f n)
  (let ((m (- n 1)))
    (if (< m 0) 'done (let* ((k m)) (f k)))))
(display (f 300000))
