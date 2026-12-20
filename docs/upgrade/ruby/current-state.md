# 出発点の現状(Ruby の実装)

この文書は、引き上げを始める時点の実装の状態を、目標水準(`../common/goal.md`)に対する絶対的な状態として書く。計画のセッションが、コードを開き直さずに、足りないものと使えるものを把握するためのものである。フェイズが進んだら、この文書ではなく、コードと受け入れテストの結果を正とする。

- 調べたコミット: `f5ccf51f88deb9a1e5e0cb26a47942e27b5eb59d`(2026-06-04 15:12:22 +0900、`GitHub action sha pinning`)
- 調べた日: 2026-12-11
- 行番号は、すべてこのコミットのものである。パスはリポジトリのルートからの相対である。
- 「確かめた」と書いたものは、実行ファイルを実際に走らせた結果である。「推測」と書いたものは、コードを読んだだけの判断である。

## 1. 版、ツールチェーン、依存

### ツールチェーン

| 項目 | 値 | 根拠 |
| --- | --- | --- |
| Ruby の版の指定 | `3.2.3` | `.ruby-version:1` |
| Gemfile の Ruby の制約 | `ruby '~> 3.2'` | `Gemfile:4` |
| CI の Ruby | 3.2(ubuntu、windows、macos)と 3.3(ubuntu だけ) | `.github/workflows/ci.yml:15-23` |
| 調べた環境 | Ruby 3.3.6、Bundler 4.0.18(Ruby に付属の既定は 2.5.22) | `ruby --version`、`gem list bundler` |
| YJIT | 調べた環境の Ruby は YJIT なしでビルドされていた(`ruby --yjit` が警告を出す) | 確かめた |

`Gemfile.lock` はコミットされていない。`.gitignore:7` が `Gemfile.lock` を無視している。そのため、依存の版も Bundler の版も、`bundle install` を走らせた日に解決される。2026-12-11 に解決すると 37 個の gem が入った(例: rubocop 1.93.0、sinatra 4.2.2、rspec 3.13.2、rack 3.2.9)。

### 直接の依存

| gem | 制約 | 用途 | 群 |
| --- | --- | --- | --- |
| sinatra | `>= 3.2` | Web UI(`web/app.rb`) | 既定 |
| sinatra-contrib | `>= 3.2` | Web UI の JSON 応答(`sinatra/json`) | 既定 |
| rackup | `>= 1.0` | Web UI の起動 | 既定 |
| webrick | `~> 1.8` | Web UI のサーバ | 既定 |
| rspec | `~> 3.13` | 単体テスト | development, test |
| simplecov、simplecov-html | `~> 0.22`、`~> 0.13` | カバレッジ | development, test |
| rubocop | `~> 1.65` | リント | development, test |

処理系の本体(`lib/`、`bin/`)は gem に依存しない。使っているのは標準ライブラリの `optparse`(`bin/sucheme:6`)、`strscan`(`lib/sucheme/lexer.rb:3`)、`stringio`(`lib/sucheme/primitives.rb:3`)だけである。gem を1つも入れていない環境で `ruby bin/sucheme <file>` が動くことを確かめた。受け入れテストは Bundler なしで走らせられる。

## 2. 出発点の測定(ベースライン)

キットの受け入れテストで測った結果である。実装が `import` 宣言を受け付けないため、`--no-prelude`(import 宣言を前に足さない形)で測った。前置きつきの通常の形では、すべてのプログラムの先頭の `(import ...)` で `Error: Unbound variable: import` になり、合格は 0 件だった。

```bash
python3 docs/upgrade/common/acceptance/run_acceptance.py --cmd "ruby bin/sucheme" --no-prelude --json baseline.json all
```

| 基準 | 合格 | 全体 | 満たすか |
| --- | --- | --- | --- |
| probes(判定のあるプローブ) | 46 | 94 | いいえ |
| identifiers(必須識別子) | 479 | 557 | いいえ |
| r7rs(準拠テストの節) | 3 | 18 | いいえ(合格したテストは 357 件) |

### プローブ(分類ごと)

| 分類 | 合格 / 判定のあるもの | 合格しなかったもの |
| --- | --- | --- |
| continuation | 4 / 6 | `reentry`、`dynamic-wind-reentry` |
| core | 12 / 18 | `assoc-member`、`equivalence`、`let-forms`、`list-ops`、`printing`、`shadow-syntax-keyword` |
| macro | 7 / 12 | `hygiene-swap`、`hygiene-introduced-binding`、`referential-transparency`、`custom-ellipsis`、`ellipsis-escape` |
| numeric | 3 / 12 | `bignum-division`、`complex`、`exactness-prefix`、`exactness`、`floor-truncate`、`nan-inf`、`r7rs-integer-ops`、`rational`、`string-conversion` |
| r7rs | 6 / 21 | `boolean-literals`、`case-lambda`、`cond-expand`、`define-record-type`、`define-values`、`delay-force`、`error-object`、`eval-environment`、`guard-raise`、`guard-reraise`、`import`、`list-procedures`、`parameterize`、`raise-continuable`、`write-cyclic` |
| robustness | 3 / 7 | `deep-recursion-10k`、`deep-recursion-100k`、`deep-recursion-1m`、`equal-long-list` |
| string | 4 / 10 | `bytevectors`、`case-folding`、`char-names`、`optional-ranges`、`read-char`、`read-line` |
| tco | 7 / 8 | `apply` |

`ops` の6本と、`numeric`、`string` の観察用(`kind: observe`)のプローブは判定しない。

落ちたプローブを、出力の最初の誤りの原因でまとめると、次のようになる。原因が1つで多くのプローブが落ちているものがある。

| 原因 | 落ちたプローブ | 備考 |
| --- | --- | --- |
| リストやベクタの中の真偽値を `true`、`false` と印字する | `assoc-member`、`equivalence`、`let-forms`、`list-ops`、`exactness-prefix`、`exactness`、`string-conversion`、`boolean-literals`、`define-record-type`、`delay-force`、`read-char` の11本 | この11本は、出力の `true`→`#t`、`false`→`#f` の置き換えだけで期待に一致する。5章の D1 |
| 再入できる継続がない | `reentry`、`dynamic-wind-reentry` | Ruby の `UncaughtThrowError` のトレースで止まる |
| ホストの再帰の深さ | `deep-recursion-*` の3本、`equal-long-list`、`tco/apply` | `SystemStackError` のトレースで止まる |
| 衛生性と構文の名前の扱い | `hygiene-*` の2本、`referential-transparency`、`shadow-syntax-keyword`、`custom-ellipsis`、`ellipsis-escape` | 4.7 |
| 数値 | `bignum-division`(誤った値)、`rational`(`1/1`)、`complex`、`floor-truncate`、`nan-inf`、`r7rs-integer-ops` | 4.5 |
| 例外のオブジェクトが文字列になる | `guard-raise`、`guard-reraise`、`error-object`、`raise-continuable` | 4.3 |
| 未実装の構文と手続き | `case-lambda`、`cond-expand`、`import`、`eval-environment`、`list-procedures`、`define-values`(ドット付きの仮引数)、`parameterize`(パラメータを呼べない)、`write-cyclic`、`bytevectors`、`case-folding`、`char-names`、`read-line`、`optional-ranges` | 4.8、4.9 |
| `display` が入れ子の文字列と文字を `write` の形で書く | `printing` | `(display '(a "b" #\c))` が `(a "b" #\c)` になる |

### 欠けている必須識別子(ライブラリごと)

欠けているのは 78 個である。

| ライブラリ | 欠け / 全体 | 主なもの |
| --- | --- | --- |
| base | 45 / 238 | バイトベクタの一式(`bytevector` など 13 個)、`cond-expand`、`features`、`parameterize`、`include-ci`、`syntax-error`、`exact-integer?`、`exact-integer-sqrt`、`truncate/` の3つ、`make-list`、`list-set!`、`square`、`symbol=?`、`string-copy!`、`string-fill!`、`read-string`、`read-u8`、`peek-u8`、`u8-ready?`、`write-u8`、`input-port-open?`、`output-port-open?`、`textual-port?`、`binary-port?`、`file-error?`、`read-error?`、`rationalize` |
| case-lambda | 1 / 1 | `case-lambda` |
| char | 1 / 22 | `digit-value` |
| complex | 6 / 6 | すべて |
| eval | 1 / 2 | `environment` |
| file | 4 / 10 | `delete-file`、`file-exists?`、`open-binary-input-file`、`open-binary-output-file` |
| inexact | 3 / 12 | `finite?`、`infinite?`、`nan?` |
| process-context | 4 / 5 | `command-line`、`emergency-exit`、`get-environment-variable`、`get-environment-variables` |
| r5rs | 8 / 222 | 複素数の5個、`rationalize`、`string-fill!` など |
| time | 3 / 3 | すべて |
| write | 2 / 4 | `write-shared`、`write-simple` |

`make-list`、`square`、`exact-integer?`、`nan?`、`finite?`、`infinite?` は、Scheme で書いた標準の定義が `lib/sucheme/evaluator.rb` にあるが、読み込みに失敗して1つも定義されていない(5章の D2)。

### 準拠テスト(節ごと)

| 節 | 判定 | 合格 / 落ち / 誤り | 止まった原因(最初の誤り) |
| --- | --- | --- | --- |
| 4.1 Primitive expression types | pass | 27 / 0 / 0 | - |
| 4.2 Derived expression types | incomplete | 20 / 0 / 2 | `case` の `else =>` が使えない。`exact-integer-sqrt` が未束縛で止まる |
| 4.3 Macros | incomplete | 1 / 1 / 2 | 衛生性の誤り。`(... ...)` が使えず `Unbound variable: ...` で止まる |
| 5 Program structure | fail | 13 / 0 / 2 | `define-values` のドット付きの仮引数 |
| 6.1 Equivalence Predicates | pass | 25 / 0 / 0 | - |
| 6.2 Numbers | incomplete | 52 / 0 / 40 | 複素数の字句、`exact-integer?`。`+inf.0` が未束縛で止まる |
| 6.3 Booleans | pass | 18 / 0 / 0 | - |
| 6.4 Lists | fail | 58 / 5 / 2 | `make-list`、`list-set!`、`member` と `assoc` の第3引数、`list-copy` の非真正リスト |
| 6.5 Symbols | fail | 13 / 0 / 4 | `symbol=?` |
| 6.6 Characters | fail | 66 / 6 / 7 | 非 ASCII の文字の属性、`#\x` の16進の文字、`digit-value` |
| 6.7 Strings | incomplete | 16 / 0 / 0 | `#\x1F700` を読めず `Unbound variable: 1F700` で止まる |
| 6.8 Vectors | fail | 40 / 3 / 0 | `vector->list` の範囲、重なる `vector-copy!` |
| 6.9 Bytevectors | incomplete | 0 / 0 / 0 | `#u8(` を読めず `Unknown # syntax: #u` で止まる |
| 6.10 Control Features | memory | 0 / 0 / 0 | 循環するリストを渡した `map` が、Ruby の配列に写そうとしてメモリを使い果たす(5章の D7) |
| 6.11 Exceptions | incomplete | 7 / 5 / 5 | 誤りのオブジェクトが文字列。`file-error?`、`read-error?` が未束縛 |
| 6.12 Environments and evaluation | fail | 1 / 0 / 3 | `environment` |
| 6.13 Input and output | incomplete | 0 / 0 / 0 | `#u8(` を読めない |
| 6.14 System interface | incomplete | 0 / 0 / 1 | `get-environment-variables` |

節は1つのプログラムとして読まれる。リーダはファイル全体を先に字句に分けるので(4.10)、読めない字句が1つあると、その節は1件も走らない(6.9、6.13)。

### ベンチマーク

`bench` を1回(各プログラム5回の中央値)測った。7本とも正しい出力を出した。測定中に別のプロセスも走っていたので、値には揺れがある。基準値はフェイズ0で測り直して記録する。

| プログラム | 中央値(秒) |
| --- | --- |
| startup | 0.091 |
| tak | 1.957 |
| fib | 3.142 |
| string | 5.274 |
| list | 9.405 |
| sieve | 11.202 |
| loop | 14.762 |

## 3. 構造

| パス | 行数 | 中身 |
| --- | --- | --- |
| `bin/sucheme` | 106 | CLI。`OptionParser` で `-e`、`-l`、`-i` などを読み、ファイルを評価するか REPL を起動する |
| `lib/sucheme/lexer.rb` | 406 | `StringScanner` による字句解析。トークンに行と桁を持つ |
| `lib/sucheme/parser.rb` | 141 | 再帰下降の構文解析。トークンの列から S 式を作る |
| `lib/sucheme/evaluator.rb` | 1636 | 評価器。特殊形式、マクロの照合と展開、Scheme で書いた標準の定義(読み込みに失敗している) |
| `lib/sucheme/primitives.rb` | 1662 | 組み込みの手続き(`prim(env, 'name') { ... }` の呼び出しが 216 か所。一部はループで複数を定義する。同じ名前の再定義もある) |
| `lib/sucheme/types.rb` | 531 | 値のクラス(`SchemePair`、`SchemeSymbol`、`SchemeChar` など)と印字 |
| `lib/sucheme/environment.rb` | 59 | 文字列をキーにしたハッシュの親の鎖 |
| `lib/sucheme/repl.rb` | 124 | REPL。括弧を数えて継続行を判定する |
| `lib/sucheme/errors.rb` | 11 | 例外のクラス(`SuchemeError` とその下位) |
| `web/app.rb`、`web/public/index.html` | 63(と HTML 1枚) | Sinatra の Web UI(5秒の時間切れ、サンドボックスの環境) |
| `spec/` | 1666 | RSpec のテスト(274 例) |
| `samples/` | 10 本 | 例のプログラム(期待する出力はない) |
| `benchmarks/benchmark.rb` | 95 | Ruby の `Benchmark` で tak、fib などを測る |

処理の流れは次のとおりである。展開の段はなく、マクロは評価の途中で、その形式を評価するたびに展開する。

```mermaid
flowchart LR
    F[ファイル全体の文字列] --> L[Lexer.tokenize<br/>全トークンの配列]
    L --> P[Parser.parse_all<br/>S 式の配列。位置は捨てる]
    P --> E[Evaluator.eval_expr<br/>S 式を直接たどる。特殊形式は名前で分岐]
    E -->|マクロなら展開して同じループへ| E
    E --> PR[Primitives<br/>$stdout へ直接書く]
    E --> ENV[Environment<br/>文字列キーのハッシュの鎖]
```

`Evaluator` と `Primitives` はモジュールの特異メソッドの集まりで(`lib/sucheme/evaluator.rb:5`、`lib/sucheme/primitives.rb:7`)、大域の環境はモジュールのインスタンス変数 `@global_env` に1つだけ持つ(`lib/sucheme/evaluator.rb:6-12`)。

## 4. 目標水準の項目ごとの状態

### 4.1 評価器と末尾呼び出し

評価器は、S 式をそのままたどる再帰の評価器に、末尾の位置だけ `loop` と `next` で回る形を足したものである。

```ruby
# lib/sucheme/evaluator.rb:355-370
            args = eval_args(expr.cdr, env)

            case proc
            when SchemePrimitive
              return proc.call(*args)
            when SchemeProcedure
              new_env = bind_args(proc, args)
              body = proc.body
              # Execute body with tail call in last position
              result = eval_body(body, new_env)
              if result.is_a?(SchemeTailCall)
                expr = result.expr
                env = result.env
                next
```

- 末尾でない位置(引数、`if` の条件、`let` の初期値など)は `eval_expr` をホストの再帰で呼ぶ。Scheme の再帰の深さがそのまま Ruby のスタックの深さになる。
- 末尾の位置で `next` するのは、`if`、`and`、`or`、`when`、`unless`、`begin`、`let` の仲間、`cond`、`case`、`do`、`let-syntax`、手続きの本体である。`tco` のプローブは 8 本中 7 本が通る。
- 通らないのは `apply` である。`apply` は組み込みの手続きで、中で `Evaluator.apply` を呼び、それが `eval_expr` を入れ子に呼ぶ(`lib/sucheme/primitives.rb:1091-1103`、`lib/sucheme/evaluator.rb:383-400`)。同じ形で、`cond` の `=>`(`lib/sucheme/evaluator.rb:645-648`)、`call-with-values` の消費側(`lib/sucheme/evaluator.rb:309-314`)、`dynamic-wind`、`map`、`for-each`、`eval` も、呼んだ手続きを末尾で呼ばない。
- `guard`、`parameterize`、`receive`、`fluid-let`、`include` の本体は、ホストのループで式を順に評価するだけで、最後の式も末尾の位置にならない(`lib/sucheme/evaluator.rb:1104-1115` など)。
- 歩数で区切る評価、中断、再開の仕組みはない。

使える部品: 特殊形式ごとの意味(`eval_let`、`eval_do` など)は、新しい評価器の中間表現への変換を書くときの参考になる。評価器の形そのものは、継続と深い再帰の要求を満たせない(7章)。

### 4.2 継続と dynamic-wind

継続は Ruby の `catch` と `throw` で作っている。脱出にしか使えない。

```ruby
# lib/sucheme/evaluator.rb:402-409
      def call_with_cc(proc)
        tag = :"cc_#{object_id}_#{rand(100_000)}"
        cont = SchemeContinuation.new(tag)
        result = catch(tag) do
          apply(proc, [cont])
        end
        result
      end
```

- `catch` の外に出たあとで継続を呼ぶと、Ruby の `UncaughtThrowError` のトレースを出して終了コード 1 で止まる(確かめた。`continuation/reentry` の形)。
- 札の名前を `rand(100_000)` で作るので、同時に生きている継続の札が偶然に一致しうる(推測。確率は低い)。
- `dynamic-wind` は Ruby の `ensure` で `after` を呼ぶ(`lib/sucheme/primitives.rb:1160-1168`)。継続による脱出では `before`、`after` の順と回数が合う(`in out 42` を確かめた)。再入は継続がないので扱えない。
- `exit` は Ruby の `Kernel#exit` を呼ぶ(`lib/sucheme/primitives.rb:1231-1234`)。`SystemExit` が `ensure` を通るので、`dynamic-wind` の `after` は結果として呼ばれる(確かめた)。`emergency-exit` はない。

基準が求めるもの: 何度でも再入できる継続と、継続で出入りするたびの `before` と `after`(`../common/architecture.md` の1章と2章)。いまの仕組みには、生かせる部分がない。

### 4.3 例外

例外は Ruby の例外(`SuchemeError` の下位のクラス)で、Scheme の値は持たず、文字列のメッセージだけを持つ。

```ruby
# lib/sucheme/primitives.rb:1178-1184
        prim(env, 'raise') do |obj|
          raise EvalError, scheme_write(obj)
        end

        prim(env, 'raise-continuable') do |obj|
          raise EvalError, scheme_write(obj)
        end
```

```ruby
# lib/sucheme/evaluator.rb:1208-1210
        rescue SuchemeError, StandardError => e
          guard_env = Environment.new(env)
          guard_env.define(var, e.message)
```

- `(guard (e (#t e)) (raise 42))` の `e` は数 42 でなく文字列 `"42"` になる。`(guard (e ((symbol? e) e)) (raise 'boom))` は捕まえられずに止まる(確かめた)。
- `with-exception-handler` は `rescue` で書いてあり、ハンドラの戻り値が thunk 全体の値になる。`(+ 1 (raise-continuable 5))` をハンドラ `(lambda (e) 10)` で囲むと、11 でなく 10 になる(確かめた)。同じ手続きが2回定義されていて、後のもの(`lib/sucheme/primitives.rb:1575-1583`)が前のもの(`1170-1176`)を上書きしている。
- `error-object?` は「文字列か」、`error-object-irritants` は常に `()` である(`lib/sucheme/primitives.rb:1486-1488`)。
- `guard` は `StandardError` をすべて捕まえるので、処理系の内部の不具合(`NoMethodError` など)や `UncaughtThrowError` も Scheme の誤りとして捕まえてしまう。
- 処理系が上げる誤り(`(car 5)`、未束縛の変数、引数の数)は、文字列としてなら `guard` で捕まえられる。
- `file-error?`、`read-error?` はない。ファイルを開けないときは Ruby の `Errno::ENOENT` がそのまま上がる。

使える部品: `SuchemeError` の下位のクラス(`TypeError`、`ArityError`、`UnboundVariableError`)の区別は、「閉じた集合の失敗の種類」(`../common/architecture.md` の3章)の出発点になる。ただし `Sucheme::TypeError` は Ruby の組み込みの `TypeError` と同じ名前で、名前空間の外では取り違えやすい。

### 4.4 値の表現

値は、Ruby のオブジェクトをそのまま使うものと、専用のクラスの混ざりである。整数、有理数、浮動小数点数は `Integer`、`Rational`、`Float`、文字列は Ruby の `String`、真偽値は `true` と `false`、空リストは `SchemeNull::INSTANCE`、未指定の値は `SchemeVoid::INSTANCE`(`lib/sucheme/types.rb`)。

- 値の種類は閉じていない。`define-record-type` のレコードは Ruby の `Hash` である(`lib/sucheme/evaluator.rb:1057`)。`make-parameter` の値(`SchemeParameter`)は手続きとして呼べず、`(p)` が `Not a procedure: #<parameter>` になる(確かめた)。
- 印字は、各クラスの `to_s` と、3か所に複製された `scheme_write` と `scheme_display`(`lib/sucheme/types.rb:101-110`、`lib/sucheme/evaluator.rb:1307-1330`、`lib/sucheme/primitives.rb:1600-1624`)に分かれている。ペアの印字は `to_s` で、真偽値を Ruby の `true.to_s` で書く。

```ruby
# lib/sucheme/types.rb:89-110(抜粋)
    def pair_to_s
      result = scheme_write(car)
      case cdr
      when SchemePair
        "#{result} #{cdr.send(:pair_to_s)}"
      ...
    def scheme_write(obj)
      case obj
      when String
        "\"#{Sucheme.escape_string(obj)}\""
      when SchemeChar
        obj.write_repr
      else
        obj.to_s
```

- リテラルの変更を断る仕組みはない。`(define s "abc") (string-set! s 0 #\z)` が通る(確かめた)。
- `symbol->string` はシンボルの名前の文字列そのものを返す(`lib/sucheme/primitives.rb:692-696`)。結果に `string-set!` すると、シンボルの名前が書き換わる。`(string-set! (symbol->string 'foo) 0 #\z)` のあと、`'foo` が `zoo` と印字された(確かめた)。
- `eqv?` は数を `==` とクラスで比べる(`lib/sucheme/primitives.rb:1626-1635`)。`(eqv? 0.0 -0.0)` が `#t` になる(確かめた)。
- 組み込みの手続きは Ruby のブロックなので、引数の数を検査しない。`(car '(1) 99)` は 1 を返し、`(cons 1)` は `(1 . )` を書く(確かめた)。

### 4.5 数値塔

Ruby の `Integer` は上限のない整数で、`Rational` と `Complex` も組み込みである。この実装は `Integer` と `Rational` をそのまま値に使っている。

- 黙った桁あふれはない。`(* 99999999999 99999999999)` と `(expt 2 100)` は正しい(確かめた)。
- `quotient` が浮動小数点を経由するので、大きな整数で誤った値を黙って返す。`(quotient (expt 10 30) 7)` が `142857142857142852444009529344` になる(正しくは `142857142857142857142857142857`)。

```ruby
# lib/sucheme/primitives.rb:72-78
        prim(env, 'quotient') do |a, b|
          check_integer('quotient', a)
          check_integer('quotient', b)
          raise EvalError, "Division by zero" if b.zero?

          (a.to_i.fdiv(b.to_i)).truncate
        end
```

- 正規化が1か所にない。`/` だけが分母1の有理数を整数に戻す(`lib/sucheme/primitives.rb:62-65`)。`(* 2/3 3/2)` は `1/1`、`#e1.5e3` は `1500/1` になる(確かめた)。Ruby の `Rational` 同士の演算は、分母が1でも `Rational` のまま返る(Ruby 3.3.6 で確かめた)。
- `/` は不正確な 0 で割っても誤りにする(`lib/sucheme/primitives.rb:56-58`)。`(/ 1.0 0)`、`(/ 0.0 0.0)` が `Division by zero` になる(確かめた)。
- `+inf.0`、`-inf.0`、`+nan.0` を数として読まない(シンボルになる)。不正確な無限大は Ruby の `Float#to_s` のまま `Infinity`、`NaN` と印字する。`1.`、`0.` も数として読まない(`lib/sucheme/lexer.rb:384-405`)。
- 不正確な数の印字は `Float#to_s` のままである。`1e21` は `1.0e+21`、`1e-7` は `1.0e-07` になる(確かめた)。小数点は必ず付く。
- `#e1e400` は Ruby の `FloatDomainError` のトレースで止まる(`lib/sucheme/lexer.rb:335`、確かめた)。`#e` の付いた小数を、浮動小数点を経て `rationalize` で作っている。
- `(sqrt -4)` は `Math::DomainError` のトレースで止まる(`lib/sucheme/primitives.rb:128-130`)。複素数はない。
- `exact-integer-sqrt`、`truncate/` とその仲間、`exact-integer?`、`nan?` などがない(2章)。
- `(= 9007199254740993 9007199254740992.0)` は `#f` で正しい(Ruby の `==` が整数と浮動小数点数を正確な値で判定することを確かめた)。

使える部品: Ruby の `Integer`、`Rational`、`Complex` を値の表現にそのまま使える。数値塔の大部分は、正規化の関数を1つ置き、字句の検査と印字を書けば満たせる見込みである(推測)。

### 4.6 文字列と Unicode

文字列は Ruby の `String`(可変、符号化を持つ)、文字は1文字の `String` を包んだ `SchemeChar` である。

- ソースのファイルを `File.read(file)` で読む(`bin/sucheme:91`)。符号化を指定しないので、ロケールで決まる `Encoding.default_external` に従う。`LANG` も `LC_ALL` もない環境では US-ASCII になり、非 ASCII の文字を含むファイルで、字句解析が Ruby の `ArgumentError`(`invalid byte sequence in US-ASCII`)のトレースで止まる(確かめた)。受け入れテストは `LC_ALL=C.UTF-8` で走るので、その下では UTF-8 で読める。
- UTF-8 のもとでは、基本多言語面の外の文字も1文字に数える。`a`、U+1F600、`b` の3文字をそのまま書いた文字列の `string-length` は 3(確かめた)。
- `string-ref` は `s[k]` である(`lib/sucheme/primitives.rb:609-616`)。ASCII だけの文字列では長さに比例する全体の時間で済むが、非 ASCII を含む文字列では、添字のたびに先頭から数える。長さ n の文字列の全文字を `string-ref` でたどる時間は、`a` の文字列で n=20000、40000、80000 が 0.46、0.83、1.43 秒、`λ` の文字列で 0.60、1.40、3.74 秒だった(確かめた)。Ruby の `String#[]` だけを測ると、`λ` の UTF-8 の文字列で n を4倍にすると約10倍、同じ中身を UTF-32LE にした文字列ではほぼ線形だった(確かめた)。
- `char-alphabetic?`、`char-numeric?`、`char-upper-case?`、`char-lower-case?` は ASCII の正規表現で判定する(`lib/sucheme/primitives.rb:767-771`)。`(char-alphabetic? #\ä)` は `#f`。
- `string-ci=?` などは `downcase` で比べ、畳み込みを使わない(`lib/sucheme/primitives.rb:642`)。`(string-ci=? "Straße" "STRASSE")` は `#f`。
- `integer->char` はサロゲートの範囲で Ruby の `RangeError` のトレースで止まる(`lib/sucheme/primitives.rb:744-747`、確かめた)。
- 文字の字句 `#\x41` を、名前 `x` の文字と数 `41` に分けて読む(`lib/sucheme/lexer.rb:239-264`)。`(write #\x41)` は `Error: not a port: 41` になる(確かめた)。文字列の中の `\x3bb;` は読める。
- `#!fold-case`、`#!no-fold-case` は `Unknown # syntax` になる(`lib/sucheme/lexer.rb:228-229`)。縦棒の識別子 `|a b|` を1つの識別子として読まない。

使える部品: Ruby の `String#downcase(:fold)`(Unicode の畳み込み。`"Straße".downcase(:fold)` が `"strasse"`)、正規表現の `\p{Alpha}`、`\p{Nd}` などの文字の属性(Ruby 3.3.6 で確かめた)。

### 4.7 マクロと衛生性

`syntax-rules` は、パターン変数の名前を文字列のキーにしたハッシュで照合し、テンプレートに置き換えるだけで、改名をしない(`lib/sucheme/evaluator.rb:872-1008`)。

```ruby
# lib/sucheme/evaluator.rb:882-894
      def match_pattern(pattern, form, literals, bindings)
        case pattern
        when SchemeSymbol
          if literals.include?(pattern.name)
            # Literal must match exactly
            form.is_a?(SchemeSymbol) && form.name == pattern.name
          elsif pattern.name == '_'
            true
          else
            # Pattern variable - matches anything
            bindings[pattern.name] = form
            true
```

- 衛生性がない。`swap!` の一時変数 `tmp` と同じ名前の利用者の変数を入れ替えると `(1 2)` のまま(正しくは `(2 1)`)。`my-or` の一時変数 `t` と同じ名前の変数を渡すと `#f` になる(正しくは 5。どちらも確かめた)。
- 特殊形式は、環境を見る前に、先頭のシンボルの名前だけで分岐する(`lib/sucheme/evaluator.rb:54-55`)。`(define (f if) (if 1 2 3))` は、仮引数の `if` を呼ばず、特殊形式の `if` として 2 を返す(`shadow-syntax-keyword`)。変数として参照するだけなら `(define (f if) (+ if 1))` は動く。
- リテラルの照合は名前の一致だけである(`free-identifier=?` に当たる判定がない)。
- `(... ...)` による省略記号の退避と、独自の省略記号は使えない。
- マクロは、形式を評価するたびに展開し直す(`lib/sucheme/evaluator.rb:349-353`)。ループの中のマクロの呼び出しは、反復のたびに展開の費用がかかる。
- マクロは大域の環境に値として置かれる(`SchemeMacro`)。`define-syntax` は `eval_define_syntax`(`lib/sucheme/evaluator.rb:819-829`)で、展開器と評価器が分かれていない。

基準が求めるもの: 構文環境と改名による衛生(`../common/architecture.md` の7章)。いまの照合と置き換えの関数は、改名を足す土台としては使いにくい(パターン変数とリテラルを名前の文字列で扱っているため)。

### 4.8 ライブラリと import

- `import`、`define-library`、`cond-expand`、`features` はない。`import` は未束縛の変数として誤りになる。
- 環境は処理系に1つで、ライブラリごとの環境はない。
- `eval` は第2引数を無視して大域の環境で評価する(`lib/sucheme/primitives.rb:1465-1467`)。`interaction-environment` などはシンボルを返すだけである(`lib/sucheme/primitives.rb:1452-1463`)。`environment` はない。
- 標準の手続きは、ほぼすべて Ruby で書かれている。Scheme で書いた定義(`lib/sucheme/evaluator.rb:1343-1624`)は読み込みに失敗していて働いていない(5章の D2)。

### 4.9 ポートと入出力

- ポートは Ruby の `IO` か `StringIO` を包んだ `SchemePort` である(`lib/sucheme/types.rb:375-424`)。テキストとバイナリの区別はなく、バイナリポートとバイトベクタはない。
- `current-output-port` は呼ぶたびに `$stdout` を包んだ新しいポートを返す(`lib/sucheme/primitives.rb:987-989`)。パラメータではない。`display` などはポートを省くと `$stdout` に直接書く(`lib/sucheme/primitives.rb:892-896`)。`with-output-to-string` は大域変数 `$stdout` を差し替える(`lib/sucheme/primitives.rb:1410-1420`)。
- `read` は1行を読んで構文解析する(`lib/sucheme/primitives.rb:918-925`)。複数行にまたがるデータを読めない。`(read (open-input-string "(1\n 2)"))` は `Unexpected EOF in list` になる(確かめた)。
- `read-string`、`read-u8` などがない(2章)。
- 標準エラーへ書く前に標準出力を書き出さない。出力をパイプにつなぐと、`(display "hello") (car '())` の出力が、誤りの行のあとに出る(確かめた)。

### 4.10 誤りの位置

- 字句解析器はトークンに行と桁を持たせる(`lib/sucheme/lexer.rb:23`)が、構文解析器がデータを作るときに捨てる(`lib/sucheme/parser.rb:44-49`)。評価器は位置を知らない。
- 実行時の誤りは `Error: car: not a pair: 5` の形で、ファイルの名前も位置もない。字句の誤りだけが、メッセージの中に `<file>:<line>:<col>` を含む。
- ファイル全体を先に字句に分けて構文解析するので(`lib/sucheme/evaluator.rb:30-36`)、ファイルの後ろの方に読めない字句があると、前の方の式も1つも実行されない。

### 4.11 資源の上限と深い再帰

資源の上限の仕組みはない。Ruby の例外のうち `SuchemeError` 以外は、CLI が捕まえずに、Ruby のスタックトレースを標準エラーに出して終了コード 1 で止まる(`bin/sucheme:90-98`)。

| 処理 | 再帰の形 | 確かめた上限(既定の設定) |
| --- | --- | --- |
| 評価(末尾でない再帰) | `eval_expr` → `eval_args` → `eval_expr` | `(f n)` の形で約 1830 段。1840 段で `SystemStackError` |
| 印字 | `pair_to_s` が cdr ごとに再帰(`lib/sucheme/types.rb:89-99`) | 約 9300 要素のリストを `write` できない |
| `equal?` | car と cdr の両方で再帰(`lib/sucheme/primitives.rb:1637-1650`) | 20 万要素のリストで `SystemStackError` |
| 構文解析 | `parse_expr` と `parse_list` の相互再帰 | 未測定(入れ子の深さに比例する再帰) |
| 環境の探索 | `Environment#lookup` が親の鎖で再帰(`lib/sucheme/environment.rb:13-21`) | 未測定(字句の入れ子の深さに比例) |
| 準引用、展開 | `eval_quasiquote`、`append_lists`、`instantiate_template` が再帰 | 未測定 |

深さの上限は、Ruby の VM スタックの大きさで決まる。Ruby 3.3.6 に付属の `ruby(1)` の文書は、`RUBY_THREAD_VM_STACK_SIZE` を「スレッドを作るときの VM スタックの大きさ。既定は 64 ビットの CPU で 1048575」と書いている。環境変数 `RUBY_THREAD_VM_STACK_SIZE=1073741824` を与えると、C のスタックを 8 MiB に制限したままでも、末尾でない再帰の 100 万段が最後まで走った(確かめた)。これは環境変数に頼る回避策であり、`goal.md` の「ホストの言語のスタックの深さに左右されない」と、資源の尽き方の基準(Scheme の誤りとして終了コード 1)を満たさない。

### 4.12 循環するデータ

- `write` と `display` は循環するリストで `SystemStackError` のトレースを出して止まる(確かめた)。datum ラベルの読み書き、`write-shared`、`write-simple` はない。
- `equal?` は循環するデータで止まらない(推測。再帰で書いてあり、訪問済みの記録がない)。
- `list?` は訪問済みのハッシュを持ち、循環するリストで `#f` を返す(`lib/sucheme/primitives.rb:299-316`、確かめた)。
- `map` と `for-each` は、引数のリストを先に Ruby の配列に写すので、循環するリストを渡すとメモリを使い果たす(5章の D7)。
- ごみの回収: Ruby の GC は循環する参照も回収する。循環する配列の対を 200 万回作って捨てても、常駐メモリは増えなかった(Ruby 3.3.6 で確かめた)。シンボルの表 `SchemeSymbol::INTERNED` は強い参照のハッシュで、`string->symbol` で作ったシンボルは回収されない(`lib/sucheme/types.rb:117-121`)。

### 4.13 表示に依存しない入口(セッション)

- セッションに当たるものはない。評価器はモジュールの特異メソッドで、大域の環境もモジュールに1つだけ持つ(`lib/sucheme/evaluator.rb:6-12`)。`make_global_env` を呼ぶたびに `@global_env` が上書きされ、`eval` と `load` はその最後の環境を使う(`lib/sucheme/primitives.rb:1441-1450`、`1465-1467`)。複数の処理系を1つのプロセスで並べて持てない。Web UI はリクエストごとに `make_sandbox_env` を呼ぶので、同時のリクエストで `eval` の環境が入れ替わりうる(推測)。
- `Repl#eval_string`(`lib/sucheme/repl.rb:50-55`)は評価の結果を返すが、プログラムの出力は `$stdout` に直接書かれる。
- REPL の継続行の判定は、括弧を数える(`lib/sucheme/repl.rb:80-111`)。文字 `#\(`、ブロックコメント、`#|...|#` を考えない。保留の入力全体を毎回数え直す。
- 歩数での区切りはない。中断は Ruby の `Interrupt` を REPL で捕まえるだけである(`lib/sucheme/repl.rb:38-40`)。

### 4.14 CLI の約束

| 約束(`../common/cli-contract.md`) | いまの振る舞い(確かめた) | 満たすか |
| --- | --- | --- |
| `sucheme <file>` で実行し終了コード 0 | 実行する。終了コード 0 | はい |
| 捕まえられない誤りで `error: <file>:<line>:<column>: <説明>`、終了コード 1 | `Error: car: not a pair: 5`。位置もファイル名もない。Ruby の例外(`SystemStackError` など)ではスタックトレース | いいえ |
| `exit` の引数から終了コード | `#f` は 1、整数は下位8ビット(`(exit 256)` は 0)。`(exit 3.5)` は 3(正しくは 1) | 一部 |
| `emergency-exit` | ない | いいえ |
| ファイルを開けないとき `cannot read <file>: <理由>`、66 | `sucheme: cannot open file: <file>`、終了コード 1(`bin/sucheme:86-89`) | いいえ |
| 標準出力に書けないとき 74 | `/dev/full` へ書くと `Errno::ENOSPC` のトレース、終了コード 1 | いいえ |
| 引数なしで REPL、プロンプト `> ` | REPL は起動するが、あいさつを書き、プロンプトは `sucheme> `、結果は `;; => 5` の形(`lib/sucheme/repl.rb:5`、`16-18`、`33`)。誤りは標準出力に `;; Error: ` で書く | いいえ |
| `--version` で1行、0 | `Sucheme 0.1.0`、0 | はい |
| `--help`、`-h` で使い方、0 | `OptionParser` の使い方、0 | はい |
| 知らないオプションで名前を標準エラーに書き 64 | `OptionParser::InvalidOption` のトレース、終了コード 1 | いいえ |
| `import` 宣言を受け付ける | 受け付けない | いいえ |
| `(command-line)` | ない。`bin/sucheme:93` で引数のリストを作っているが、どこにも渡していない | いいえ |
| 標準エラーの前に標準出力を書き出す | 書き出さない(4.9) | いいえ |
| 出力をパイプにつないでも欠けない | プログラムの終わりまで走れば書き出される。ただし `head` で途中で閉じると終了コード 141 だった(SIGPIPE による終了と推測) | 一部 |

### 4.15 テスト

- RSpec の 274 例(`spec/sucheme/` の5ファイル)。すべて通る(調べた環境で `bundle exec rspec spec/` が 27.8 秒、カバレッジ 66.16%)。
- テストは Ruby の値を比べる形で、印字した文字列を見ない。そのため、真偽値の印字の不具合(D1)や `display` の不具合を検出できない。
- Scheme の振る舞いのテスト(期待する出力つきの `.scm`)はない。`samples/` は例で、期待する出力を持たない。
- 規模のテストは、末尾呼び出しの 10 万回が2例ある(`spec/sucheme/evaluator_spec.rb:276`、`280`)。末尾でない深い再帰、循環するデータ、長いリストの印字のテストはない。

### 4.16 Web の実行環境(`web-runtime.md`)

| 項目 | いまの状態 | 根拠 |
| --- | --- | --- |
| 手段 | ブラウザの中で評価する形は無い。いまの Web UI は Sinatra のサーバで評価する。この形は目標の基準を満たさない | `web/app.rb:20`、`42` |
| 依存 | sinatra など4つの gem が Web UI のためにある。処理系の本体が読むのは、標準の `strscan` と `stringio` だけ | `Gemfile:6-9` |

手段は、CRuby を WASM にした外部の実行環境(ruby.wasm。npm の `@ruby/<版>-wasm-wasi`)の上で、処理系の本体(`lib/`)をそのまま動かす形になる。ruby.wasm は Web 版だけの依存にし、Web 用のディレクトリの `package.json` とロックファイルに置く。`Gemfile` には入れない。計画で、次を確かめる。

- 処理系が対象にする Ruby の版(`.ruby-version` は 3.2.3)に合う ruby.wasm のパッケージの版。
- ブラウザで WASI のホストが、ruby.wasm のパッケージに含まれるか、別の依存が要るか。公式の文書で確かめる。
- `lib/` のソースを仮想のファイルシステムに置くか、文字列として評価するか。Worker の中で動かす方法と、評価の契約の操作をどう作るか。
- 配布物の圧縮後の大きさと、最初の読み込みの時間。

### 4.17 利用者向けの文書(`manual.md`)

| 部 | いまの状態 |
| --- | --- |
| チュートリアル | `docs/TUTORIAL.md`(1330 行)の1ページ。例に期待する出力が無く、検査されていない |
| ユーザーガイド | 無い。`README.md` と `docs/ONBOARDING.md` に使い方がある |
| リファレンス | 無い。準拠の状況は `docs/R5RS_COMPLIANCE.md` にある(R5RS か R7RS の項目の一覧で、ライブラリごとの索引ではない) |
| プログラム集 | `samples/` に 10 本の `.scm`。期待する出力のファイルは無く、CI で走らせていない |

使える部品: いまのチュートリアルとプログラムは、新しい文書の下書きになる。ただし、例の期待する出力は、目標の水準の処理系の出力で書き直し、検査のスクリプト(`doccheck/`)で確かめてから入れる。いまの文書の扱い(移す、残す、消す)は、フェイズ0の計画で決める。

## 5. 堅牢さと正しさの具体的な欠陥

| ID | 欠陥 | 場所 | 確かめた入力と結果 |
| --- | --- | --- | --- |
| D1 | リストとベクタの中の `#t`、`#f` を `true`、`false` と印字する | `lib/sucheme/types.rb:101-110`、`226-235` | `(display (list #t #f))` が `(true false)`。プローブ11本がこれだけで落ちる |
| D2 | Scheme で書いた標準の定義が1つも読み込まれない | `lib/sucheme/evaluator.rb:1344`、`1626-1632` | 下の説明。`(square 3)` が `Unbound variable: square` |
| D3 | `quotient` が浮動小数点を経由し、大きな整数で誤った値を黙って返す | `lib/sucheme/primitives.rb:72-78` | `(quotient (expt 10 30) 7)` が 17 桁目から誤る |
| D4 | `symbol->string` の結果を変更すると、シンボルの名前が変わる | `lib/sucheme/primitives.rb:692-696` | `'foo` が `zoo` と印字された |
| D5 | ホストの再帰の深さで止まる | 4.11 の表 | 約 1830 段の再帰、約 9300 要素のリストの `write` |
| D6 | Ruby の例外がそのまま利用者に見える | `bin/sucheme:90-98` | `(sqrt -4)`、`(integer->char 55296)`、`#e1e400`、継続の再入、知らないオプション |
| D7 | `map`、`for-each` が循環するリストで止まらずメモリを使い果たす | `lib/sucheme/primitives.rb:1105-1140` | 準拠テストの 6.10 が `memory` で止まる。仮想メモリを約 1.5 GB に制限した下で `NoMemoryError`(確かめた) |
| D8 | 有理数を正規化しない | `lib/sucheme/primitives.rb:30-70` ほか | `(* 2/3 3/2)` が `1/1` |
| D9 | `with-exception-handler` のハンドラの値が thunk 全体の値になる | `lib/sucheme/primitives.rb:1575-1583` | 11 であるべき式が 10 |
| D10 | 組み込みの手続きが引数の数を検査しない | `lib/sucheme/primitives.rb:26-28` | `(car '(1) 99)` が 1 |
| D11 | Web UI のサンドボックスを `include` で抜けられる | `lib/sucheme/evaluator.rb:1178-1191`、`15-28` | 下の説明 |
| D12 | ソースの符号化をロケールに頼る | `bin/sucheme:62`、`91` | `LANG` なしで非 ASCII を含むファイルが Ruby の `ArgumentError` |

D2 の詳細: Scheme で書いた標準の定義は、Ruby のヒアドキュメント `<<~SCHEME`(`lib/sucheme/evaluator.rb:1344`)に入っている。このヒアドキュメントは引用符なしの形なので、Ruby の二重引用符の文字列と同じく逆斜線のエスケープを解釈する。`(char->integer #\0)` の `\0` が NUL の文字に、`#\a` の `\a` がベルの文字に変わり、字句解析器が `Unknown # syntax` を上げる。全体を先に構文解析するので、定義は1つも評価されない。誤りは `rescue` で握りつぶされ、`SUCHEME_DEBUG` を設定したときだけ `Warning: stdlib error: Unknown # syntax: #  at <stdlib>:256:51` と出る(確かめた)。ここには `make-list`、`square`、`exact-integer?`、`nan?`、`finite?`、`infinite?` のほか、`and`、`cond`、`let`、`do`、`parameterize` などのマクロの定義もある。マクロの定義は、読み込めたとしても、特殊形式の名前での分岐(4.7)が先に働くので使われない。

D11 の詳細: Web UI の環境は、`open-input-file`、`load` などを、誤りを上げる手続きで置き換える(`lib/sucheme/evaluator.rb:15-28`)。`include` は評価器の特殊形式で、環境を見ずに `File.read` で読む(`lib/sucheme/evaluator.rb:1185`)。サンドボックスの環境で `(include "secret.txt")` を評価すると、ファイルの中身(文字列のリテラル)が結果として返った(確かめた)。

## 6. 開発の基盤の状態

| 項目 | 状態 |
| --- | --- |
| 単体テスト | RSpec 274 例、`bundle exec rspec spec/ --format progress`。順序は乱数(`spec/spec_helper.rb:23-24`) |
| カバレッジ | SimpleCov。66.16%(調べた環境)。下限の設定はない。`docs/SOW.md:64` は 80% 以上を基準としている |
| リント | RuboCop。設定ファイル(`.rubocop.yml`)はない。既定の設定で 16 ファイルに 515 件の指摘。CI のジョブは `continue-on-error: true`(`.github/workflows/ci.yml:91`)で、落ちても緑になる |
| 型チェック | ない(RBS、型の検査の道具を使っていない) |
| ビルド | ない(解釈実行)。`bin/sucheme` を `ruby` で走らせる。Windows 向けに `bin/sucheme.bat` |
| CI | `ci.yml` の3ジョブ(test、benchmark、lint)と `release.yml`(タグで GitHub Release を作る)。受け入れテストは走らない |
| 版とリリース | `lib/sucheme/version.rb:4` が `0.1.0`。git のタグはない。`CHANGELOG.md` の 0.1.0 の日付は 2024-01-01 で、実際のコミット(2026-02-23 から)と合わない |
| ドキュメント | `README.md`、`docs/ONBOARDING.md`(セットアップと使い方)、`docs/TUTORIAL.md`(1330 行の Scheme の入門)、`docs/R5RS_COMPLIANCE.md`、`docs/SOW.md`、ADR 3本(`docs/ADR/001`〜`003`、3桁の番号)。README、ADR、`docs/R5RS_COMPLIANCE.md` は R5RS を目標とし、継続を脱出継続のみと書く(`README.md:25`、`docs/ADR/003-architecture.md:35-40`、`docs/R5RS_COMPLIANCE.md:42`) |
| 依存の更新 | `.github/dependabot.yml` はない |

文書と実態の食い違い: `docs/R5RS_COMPLIANCE.md` は R5RS の項目をほぼすべて実装済みとしているが、D1、D2、D3 のため、表に済みとある項目の一部(真偽値を含むリストの印字、大きな整数の `quotient`、Scheme で書いた定義に頼る手続き)は働いていない。`README.md:23` は「完全な数値タワー」と書くが、複素数がなく、正規化と `quotient` に誤りがある。

## 7. 進め方への示唆

### (a) R7RS を直接の目標にするか

R7RS を直接の目標にして、土台(評価器の形)から積むことを推奨する。理由:

- いまの水準を先に上げる利点が小さい。落ちている項目の多くは、評価器の形(再入できる継続、深い再帰、末尾呼び出しの4か所、例外のオブジェクト、位置)と、展開器の不在(衛生性、ライブラリ)に由来する。これらは、評価器を作り直すと書き直しになる。
- 数値、文字列、印字の不具合(D1、D3、D8 など)は局所的で、直すのは安い。ただし、印字の入口を1つにする、正規化を1か所にする、という目標の形で直すなら、新しい値の表現の上で直すほうが手戻りがない。フェイズ1の土台のスライスの中で、新しい印字の入口と数値の層を作るときに一緒に直すのがよい。
- ただし、受け入れテストの合格数を最初に動かしたいなら、D1(真偽値の印字)と D2(標準の定義のヒアドキュメント)は、それぞれ数行の変更で合格数が増える見込みがある(推測。D1 は 11 本が真偽値の印字だけで落ちていることを確かめてある)。フェイズ0の基準値を記録したあと、作り直しの前に入れるかは計画で決める。

### (b) 評価器を作り直すか、いまの構造を生かすか

| 選択肢 | 中身 | 長所 | 短所 |
| --- | --- | --- | --- |
| A. 明示的な継続の機械に作り直す(推奨) | 読み取り → 展開(構文環境と改名)→ コアの中間表現 → 継続をヒープのフレームの連結リストにした機械(`../common/architecture.md` の1章)。値の表現、印字、数値の層も新しく作る | 再入できる継続、深い再帰、歩数での区切り、位置、セッションを同時に満たせる。Ruby の VM スタックの大きさに左右されない | 作業量が最大。1歩ごとにフレームのオブジェクトを作るので、いまより遅くなりうる(ベンチマークで確かめる) |
| B. いまの再帰の評価器を残し、Ruby の機能で補う | 深い再帰は `RUBY_THREAD_VM_STACK_SIZE` を大きくして自分を起動し直す。継続は Ruby の `callcc` か `Fiber` | 変更が小さい | `callcc` は Ruby 3.3.6 で `require "continuation"` に「callcc is obsolete; use Fiber instead」と警告を出す(確かめた)。`Fiber` は1つの実行の文脈を1回ずつ再開するもので、同じ地点への多重の再入とジェネレータの全形には足りない見込み(推測。公式の文書では未確認)。歩数での区切りと位置も別に要る。資源の尽き方の基準を満たせない |
| C. 中間表現を Ruby の手続き(ラムダ)に前もって変換し、継続渡しで回す | 展開のあと、各形式を「環境と継続を受けるラムダ」に変換し、トランポリンで回す | 解析を1回で済ませ、評価のたびの分岐を減らせる | 継続をラムダの入れ子で持つと、歩数での区切りと、継続の中身の検査(デバッガ)が難しくなる。A の機械の上で、フレームの種類を減らす最適化として後から取り入れる道もある |

生かせる部品:

- 字句解析器(`lib/sucheme/lexer.rb`)の骨組み(`StringScanner`、行と桁の追跡)。数の字句、文字の名前、`#!fold-case`、`#u8(`、縦棒の識別子は書き直しが要る。ファイル全体を先に字句に分ける形は、継続行の判定と1つずつ読む形に変える。
- 組み込みの手続きの本体のうち、純粋な計算のもの(リスト、ベクタ、文字列の操作)。引数の数と型の検査を1か所に寄せる形に移す。
- RSpec のテストの一部(期待値を Ruby の値で書いたもの)は、新しい評価器の単体テストに書き直して使える。

### (c) Ruby で最適な実装にするために

生かすべき強み(Ruby 3.3.6 で確かめたもの):

- 多倍長整数と有理数と複素数: `Integer` は上限がなく、`Rational` と `Complex` は組み込みである。数値塔の正確な数は、これらを値の表現にそのまま使える。`Rational` の結果の分母が1のときに `Integer` へ戻す正規化だけは自分で書く(Ruby は戻さない)。
- 文字列の符号化: `String` は符号化を持つ。`String#downcase(:fold)` が Unicode の畳み込みをし、正規表現の `\p{...}` で文字の属性を引ける。
- 不変のオブジェクト: `Object#freeze` と `FrozenError`。リテラルの文字列、ペア、ベクタを凍らせれば、変更を断る印が言語の仕組みで手に入る(Scheme の誤りへの写しは要る)。`Data.define` は凍った値のクラスを作る。継続のフレームを不変にするのに使える。
- GC: 循環する参照も回収される(4.12)。自前の回収器は要らない見込みである。
- パターンマッチ: `case`/`in` で、中間表現の節点やフレームの種類ごとの分岐を書ける(網羅性の検査はない)。

注意すべき特性:

- 再帰の深さ: ホストの再帰の上限は VM スタックの大きさで決まり、既定では Scheme の約 1830 段で尽きた。`SystemStackError` は `StandardError` の下位でないので、`rescue => e` では捕まえられない。リーダ、プリンタ、`equal?`、展開器を含め、入力の深さに比例する再帰を残さない(`../common/architecture.md` の5章)。
- 文字列の添字: UTF-8 の文字列に非 ASCII の文字があると、`String#[]` は添字のたびに先頭から数える。文字列の表現を、コードポイントの配列にするか、UTF-32 の `String` にするか、ASCII だけのときに速い道を持つか、を設計で決める(4.6 の測定)。
- 符号化の既定: `File.read` などは、符号化を指定しないとロケールに従う。ソースと利用者のファイルを読むときは、`encoding: 'UTF-8'` を必ず指定する。
- 浮動小数点: `Float#to_s` は `Infinity`、`NaN`、`1.0e+21` を書く。R7RS の綴り(`+inf.0`、`+nan.0`)は自分で書く。`0.0 == -0.0` も `0.0.eql?(-0.0)` も真になるので、`eqv?` はビット列で比べる(`[x].pack('G')` で異なることを確かめた)。数の読み取りに `String#to_f` を使わない(字句を先に検査する)。
- 整数の除算: `Integer#/` は floor の向き、`Integer#remainder` は truncate の向き、`Integer#fdiv` は浮動小数点を返す。`floor/` と `truncate/` の仲間は、符号のすべての組み合わせでテストする。
- 大域の状態: `$stdout` の差し替え、モジュールのインスタンス変数、`throw` の札は、処理系を複数持つことと、表示の層の差し替えを妨げる。ポートとセッションの状態は、処理系のインスタンスに持たせる。
- 性能: 調べた環境の Ruby は YJIT なしのビルドだった。YJIT を前提にした性能の目標を立てるなら、CI と開発の環境で YJIT の有無をそろえる。

## 8. フェイズ0で整えるべきこと

エージェント向けのファイルは [ai-setup.md](ai-setup.md) を参照する。それ以外に、運用と CI で足りないものは次のとおりである。

- `Gemfile.lock` をコミットし、`.gitignore:7` の除外をやめる。CI と開発の両方で、ロックファイルどおりに入れる(`BUNDLE_FROZEN=true`)。Bundler の版(`BUNDLED WITH`)も固定される。
- 依存の待ち期間: Dependabot の `cooldown` と、Bundler 自身の `cooldown` の設定(ai-setup.md の5章)。
- CI に受け入れテストを足す(`LC_ALL=C.UTF-8` で、`ruby bin/sucheme` を `--cmd` に渡す)。結果の JSON を成果物に残す。基準値(合格数とベンチマーク)をフェイズ0の計画書に記録する。
- リントを止める側にする: `.rubocop.yml` を置き(`TargetRubyVersion` と、方針で外す規則)、既存の 515 件の扱い(一括で直すか、`.rubocop_todo.yml` で凍結するか)を決め、`continue-on-error` を外す。
- Ruby の版をそろえる: `.ruby-version`(3.2.3)、`Gemfile`(`~> 3.2`)、CI の行列(3.2、3.3)の扱いを決める。Bundler の `cooldown` を使うなら、Bundler 4.0.13 以上が要る(ai-setup.md の5章)。
- ワークフローのセキュリティの規則(`permissions`、`persist-credentials: false`)と、`release.yml` の作り直し(ai-setup.md の6章)。
- Scheme の振る舞いのテスト(期待する出力つきの `.scm`)の置き場所と走らせ方を決める。RSpec から走らせる形が、検証コマンドを増やさずに済む。
- 文書の整理: R5RS を目標とする記述(`README.md`、`docs/ADR/002`、`docs/R5RS_COMPLIANCE.md`)を、R7RS を目標とする記述に置き換える計画を立てる。ADR の番号の形(3桁)を、キットの `adr` スキル(4桁)に合わせるかを決める。`CHANGELOG.md` の日付を直す。
- Web UI(`web/`)の扱い: サーバで評価するいまの形は、目標水準の「5. Web の実行環境」(ブラウザの中で評価する)を満たさない(4.16)。依存の大半(sinatra など)は Web UI のためにある。残すなら D11 を直し、セッションの上に載せる計画を立てる。外すなら依存も減る。どちらにするかを人間が決める。
