;;; title: ブロックコメント #| |# とデータムコメント #;
;;; standard: r7rs
;;; expect: 5
#| block
   comment |#
(display (+ 1 #;(* 2 3) 4))
