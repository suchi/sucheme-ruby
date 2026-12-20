;;; title: 組み込み手続きのエラーをguardで捕まえる
;;; standard: none
;;; expect: caught
(display (guard (e (#t 'caught)) (car '())))
