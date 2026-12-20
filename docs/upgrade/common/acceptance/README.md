# 受け入れテスト

目標水準(`../goal.md`)に達したかを、実装のコマンドライン(`../cli-contract.md`)を通して測る。実行スクリプトは Python の標準ライブラリだけで書いてあり、実装の言語に依存しない。

## 中身

| パス | 中身 |
| --- | --- |
| `run_acceptance.py` | 実行スクリプト |
| `test_run_acceptance.py` | 実行スクリプトのテスト |
| `probes/` | 受け入れプローブ。1ファイルが1つの機能を試す。分類ごとのディレクトリ(`core`、`tco`、`continuation`、`macro`、`numeric`、`string`、`r7rs`、`ops`、`robustness`)に分ける |
| `identifiers/` | R7RS-small の各ライブラリの必須識別子の一覧 |
| `vendor/` | 外部の準拠テスト(`r7rs-tests.scm`)と、その許諾文と取得の記録 |
| `bench/` | ベンチマークのプログラム |

## 使い方

`CMD` は、プログラムのファイルを1つ引数に取って実行するコマンドである(例: `./sucheme`、`<インタプリタ> build/main`)。引数を含むときは、全体を引用符で囲む。コマンドの中の相対パス(いまの作業ディレクトリから見て存在するもののうち、`/` を含む語、`.`、`..` と、ふつうのファイルの名前)は、実行スクリプトが絶対パスに直す。`/` を含まないフォルダの名前(`python3 -m sucheme` の `sucheme`)は、パスと読まずにそのまま渡すので、パスとして渡すフォルダは `-I ./lib` のように `./` を付けて書く。プログラムは一時ディレクトリで走らせるためである。

すべての基準をまとめて確かめる:

```bash
python3 run_acceptance.py --cmd "CMD" all
```

詳しい結果を JSON で残す:

```bash
python3 run_acceptance.py --cmd "CMD" --json acceptance.json all
```

ベンチマークを測る(基準は計画で決める):

```bash
python3 run_acceptance.py --cmd "CMD" --json bench.json bench --repeat 5
```

import 宣言に対応する前の途中の進み具合を測る(この形の結果は基準を満たしたことにならない):

```bash
python3 run_acceptance.py --cmd "CMD" --no-prelude --json progress.json all
```

基準値からの後退だけを確かめる(基準を満たすまでの CI の判定)。`BASELINE` は、前に `--json` で残した結果のファイルである:

```bash
python3 run_acceptance.py --cmd "CMD" --baseline BASELINE --json acceptance.json all
```

終了コードは、選んだ SUITE の基準をすべて満たせば 0、満たさなければ 1 である。`--baseline` を付けたときは、基準ではなく後退で決まり、0 は基準を満たした印ではない。次のどれかがあれば 1 にする。

- 基準値で合格していたプローブか識別子が、合格しなくなった(消えた場合を含む)。
- 準拠テストで、基準値で合格していた節が合格しなくなった、または節の合格の件数が減った(節が消えた場合は0件と数える)。落ちたテストの名前は比べない。名前は実装の `write` の出力と fail/error の別で決まり、後退でなくても変わるためである。
- 比べられない: 基準値にない SUITE を走らせた、基準値の SUITE が読めない、基準値に合格が1件もない。

前置きの有無(`--no-prelude`)が基準値と違っても、同じ規則で項目ごとに比べる。import 宣言に対応した変更を、`--no-prelude` で取った基準値と比べて確かめるためである。

`--baseline` のファイルは走らせる前に読み、読めなければすぐ止める。`--json` と同じファイルは指定できない。`bench` には使えない。

CI では、目標の基準をすべて満たすまで `--baseline` で後退を確かめ、満たした後は `--baseline` を外して `all` の終了コードで判定する。基準値のファイルの置き場所と、更新する時機は `../process.md` の「5. 受け入れテストと CI」が決める。

コマンドの例の `run_acceptance.py` は、この README のディレクトリから走らせる形で書いた。リポジトリのルートから走らせるときは、`docs/upgrade/common/acceptance/run_acceptance.py` と書く。`CMD`、`--json`、`--baseline` の相対パスは、走らせたディレクトリを基準にする。

## 基準

| SUITE | 合格の基準 |
| --- | --- |
| `probes` | 判定のあるプローブ(`kind: check`)がすべて合格する。`kind: observe` のプローブは、出力を記録するだけで判定しない |
| `identifiers` | すべての必須識別子が使える。手続きは `procedure?` で、構文キーワードは小さな使用例で確かめる |
| `r7rs` | 準拠テストのすべての節が最後まで走り、落ちたテストと誤りが0件で、標準エラーに何も書かず、テストを1件以上記録する |
| `bench` | すべてのプログラムが正しい出力を出す。速さの目標は、計画で決める |

## 仕組み

- プローブのプログラムには、R7RS-small の標準ライブラリの import 宣言を前に足す。`standard` が `r5rs` のものには、`(import (scheme r5rs))` を足す。
- 識別子のプログラムには、調べるライブラリだけを丸ごと読み込む import 宣言を足す。本体が使う補助の名前(`display`、`procedure?` など)は、ほかのライブラリから `only` で必要なものだけを読み込む。名前を別のライブラリから誤って公開している実装を合格にしないためである。`(scheme r5rs)` の識別子には、`(import (scheme r5rs))` だけを足す。
- プローブの出力は、行末の空白と前後の空行を除き、文字の16進の表記(`#\x61`)を名前か文字そのものの表記(`#\a`)にそろえてから、期待する出力と完全一致で比べる。R7RS では同じ文字をどちらの形でも書ける。
- 文字列の中の表記(タブを `\t` と書くか `\x9;` と書くか)はそろえない。`write` の結果を期待する出力に書くプローブには、書き方が一通りに決まる文字だけを使う。そうでない文字を確かめたいときは、`display` で書くか、文字列ポートに書いて読み戻した値を比べる。
- 準拠テストは、外側の群(`(test-begin "R7RS")`)の直下の節ごとに、別のプログラムとして走らせる。1つの節が誤りで止まっても、ほかの節は測れる。
- 準拠テストのうち、循環するリストと共有する部分の `write` と `write-shared` の印字を、ラベルの番号が 0 か 1 の文字列とだけ比べる2件は、節を組むときに、印字を `read` で読み戻した値の形(循環と共有)と、読み終えたら入力が尽きることを確かめるテストへ置き換える(`run_acceptance.py` の `LABEL_TESTS`)。R7RS はラベルの番号を決めていないからである。読み戻すので、この2件は `read` が datum ラベルを読めることも前提にする。テストの数は変わらない。`vendor/` の原本は変えない。
- 準拠テストが使う `(chibi test)` の形式(`test`、`test-assert`、`test-error`、`test-values`、`test-begin`、`test-end`)は、実行スクリプトが移植可能な R7RS で定義して前に足す。実装が `(chibi test)` を持つ必要はない。ただし、その定義は `call-with-current-continuation`、`with-exception-handler`、`define-syntax` と `syntax-rules` を使う。
- 不正確な数の比較では、相対の差が 1e-5 未満なら合うとみなす。NaN は NaN と合うとみなす。
- 節の判定: `pass`(基準を満たす)、`fail`(落ちたテストか誤りがある)、`stderr`(標準エラーに書いた。捕まえられない誤りのあとも続く実装で、記録されないテストを見つけるため)、`empty`(テストを1件も記録しない)、`incomplete`(最後まで走らない)、`timeout`、`overflow`、`memory`、`runner_error`。
- 各プログラムは、新しい一時ディレクトリの中で、`LC_ALL=C.UTF-8` のもとで走る。ディレクトリには、`include` が読む `inc.scm` と、大文字で書いた `include-ci` 用の `inc-ci.scm` を置く。スタックの上限は 8 MiB に固定し、プロセスグループ全体の常駐メモリが 2 GiB を超えたら止める(Linux)。既定の制限時間は、プローブと識別子が1本60秒、準拠テストが1節120秒、ベンチマークが1本300秒で、`--timeout` で変えられる。プログラムが終わったら、残った子孫のプロセスもプロセスグループごと止める。別のセッションに移った子孫が出力を開いたままでも、出力を読むのは制限時間の2秒後までとし、そこで読み取りをやめてパイプを閉じ、`timeout` とする(読み取りのスレッドもパイプも残さない)。

## プローブのヘッダ

```text
;;; title: <1行>
;;; standard: r5rs | r7rs | none     (その機能を定める標準。none はどの標準も要求しないが重要な性質)
;;; kind: check | observe            (既定は check)
;;; prelude: r7rs | r5rs | none      (既定は、standard が r5rs なら r5rs、それ以外は r7rs)
;;; expect: <行>                     (期待する出力。複数行は行ごとに繰り返す)
;;; expect-exit: <n>                 (期待する終了コード。既定は 0)
```

プローブとベンチマークは、実装の都合で書き換えない。期待する出力は R7RS の規定から決めてある。規定が出力を決めていない箇所(浮動小数点数の印字の桁、誤りの文面と終了コードなど)は、`kind: observe` にしてある。誤りのときの終了コードと出力先は、`../cli-contract.md` が別に定める。

## 実行スクリプトのテスト

```bash
python3 -m unittest discover -s .
```

`(chibi test)` の代わりの定義の判定を、実際の Scheme で確かめるテストは、環境変数 `ACCEPTANCE_SCHEME_CMD` に処理系のコマンドを入れたときだけ走る(入れなければ飛ばす)。代わりの定義を変えたときは、R7RS に準拠した処理系を指定して走らせる。

```bash
ACCEPTANCE_SCHEME_CMD="CMD" python3 -m unittest discover -s .
```
