;;; title: dynamic-windと再突入(R5RSとR7RSにある例)
;;; standard: r5rs
;;; expect: (connect talk1 disconnect connect talk2 disconnect)
(display
 (let ((path '()) (c #f))
   (let ((add (lambda (s) (set! path (cons s path)))))
     (dynamic-wind
      (lambda () (add 'connect))
      (lambda () (add (call-with-current-continuation (lambda (c0) (set! c c0) 'talk1))))
      (lambda () (add 'disconnect)))
     (if (< (length path) 4)
         (c 'talk2)
         (reverse path)))))
