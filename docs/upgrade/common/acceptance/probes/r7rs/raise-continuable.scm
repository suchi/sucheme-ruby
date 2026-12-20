;;; title: with-exception-handlerとraise-continuable
;;; standard: r7rs
;;; expect: 43
(display (with-exception-handler
          (lambda (c) 42)
          (lambda () (+ (raise-continuable 'oops) 1))))
