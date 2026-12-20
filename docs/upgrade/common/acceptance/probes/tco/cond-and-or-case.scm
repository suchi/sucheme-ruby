;;; title: cond・and・or・caseの中の末尾呼び出し(30万回)
;;; standard: r5rs
;;; expect: done
(define (f n)
  (cond ((= n 0) 'done)
        ((odd? n) (and #t (f (- n 1))))
        (else (or #f (case 1 ((1) (f (- n 1))))))))
(display (f 300000))
