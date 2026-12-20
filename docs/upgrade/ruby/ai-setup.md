# エージェント向けのファイルを整えるための情報(Ruby の実装)

フェイズ0の最初のセッションで、エージェント向けのファイルを、キットの雛形(`docs/upgrade/common/ai/`)に合わせて整えるときの、このリポジトリに固有の情報である。手順は [ai-setup-prompt.md](ai-setup-prompt.md) にある。

- 調べたコミット: `f5ccf51f88deb9a1e5e0cb26a47942e27b5eb59d`(2026-06-04 15:12:22 +0900)
- 調べた日: 2026-12-11。調べた環境は Ruby 3.3.6、Bundler 4.0.18。
- 「確かめた」は、リポジトリの写しで実際に走らせた結果である。

## 1. いまのエージェント向けのファイル

| ファイル | 有無 | 中身 |
| --- | --- | --- |
| `.github/copilot-instructions.md` | あり(48行、日本語) | 下の要約 |
| `AGENTS.md`、`CLAUDE.md` | なし | - |
| `.claude/`(設定、フック、スキル) | なし | - |
| `.agents/` | なし | - |
| `.github/dependabot.yml` | なし | - |
| `.editorconfig` | あり(19行) | LF、末尾の改行、UTF-8、Ruby と YAML は空白2つの字下げ。エージェント向けではないが、書式の規則の正としてそのまま残す |

`.github/copilot-instructions.md` の要約:

- 1〜4行: プロジェクトの説明。「R5RS 準拠の Scheme インタープリタ」。
- 8〜11行: Ruby の規約。全ファイルに `frozen_string_literal: true`、字下げは空白2つ、RuboCop に準拠。
- 13〜22行: Scheme の値の型の一覧(`SchemeNull::INSTANCE`、`SchemePair`、`SchemeSymbol`、`SchemeChar`、`SchemeVector`、`SchemeProcedure`、`SchemePrimitive`、`SchemeMacro`、`SchemeVoid::INSTANCE`)。
- 24〜25行: 末尾呼び出しの最適化は `eval_expr` のループで、末尾の位置では `next` で回す。
- 27〜30行: テストは RSpec、`spec/sucheme/` に置き、新しい機能には必ずテストを足す。
- 32〜43行: よくある変更の型。組み込みの手続きは `prim(env, 'name') do ... end`、特殊形式は `evaluator.rb` の `eval_expr` の `case head.name` に足す。
- 45〜48行: 注意。`NULL` と `VOID` の定数を使う、シンボルは `SchemeSymbol.intern(name)` で作る、`eval_body` は末尾の位置で `SchemeTailCall` を返す。

検証コマンド、言語の規則、開発の流れ、PR とレビュー、セキュリティの規則は書かれていない。

## 2. 古い点、雛形や実態と食い違う点

| 箇所 | 食い違い | 扱い |
| --- | --- | --- |
| `.github/copilot-instructions.md:4` | 目標を R5RS としている。キットの目標は R7RS-small(`goal.md`) | 捨てる。プロジェクトの説明は雛形の AGENTS.md の「プロジェクト概要」に置き換える |
| `.github/copilot-instructions.md:11` | 「RuboCop 準拠」とあるが、設定ファイル(`.rubocop.yml`)がなく、既定の設定で 515 件の指摘がある。CI のリントは `continue-on-error: true`(`.github/workflows/ci.yml:91`)で、落ちても緑になる(確かめた) | 規則としては残す。実態を合わせるのはフェイズ0の CI の作業(current-state.md の8章) |
| `.github/copilot-instructions.md:13-22` | 型の一覧が実態より少ない。`SchemeContinuation`、`SchemePromise`、`SchemePort`、`SchemeEof`、`SchemeValues`、`SchemeParameter`、`SchemeTailCall` が抜けている。レコードは Ruby の `Hash` である(`lib/sucheme/evaluator.rb:1057`) | AGENTS.md には移さない。評価器と値の表現はフェイズ1で作り直す見込みなので、いまの構造の知識は `docs/handoff.md` に「作り直す前の構造」として移す |
| `.github/copilot-instructions.md:42-43` | 特殊形式を `case head.name` に足す型を教えている。この形は、仮引数や局所変数に `if` などの名前を使えない不具合の原因である(current-state.md の4.7) | 捨てる。新しい構文の足し方は、展開器を作るフェイズで ADR と AGENTS.md に書く |
| `.github/copilot-instructions.md:24-25`、`48` | いまのコードとは一致する(`lib/sucheme/evaluator.rb:38-39`、`483`)。ただし、この末尾呼び出しの形は、目標水準の継続と深い再帰を満たさない | `docs/handoff.md` に移す。作り直しのあとで消す |
| `.github/copilot-instructions.md:30` | 「新機能には必ずテストを追加」 | 雛形の AGENTS.md の「開発フロー」の TDD に含まれる。移さない |
| `.github/copilot-instructions.md` 全体 | 雛形では、このファイルは AGENTS.md への案内と、Copilot にコードレビューを依頼しないことだけにする | 雛形の `templates/copilot-instructions.md` で置き換える |
| `docs/ADR/001`〜`003` | ADR の置き場所が `docs/ADR/`(大文字)で、番号が3桁。雛形のスキル `adr` は `docs/adr/` と4桁 | どちらに合わせるかを、最初のセッションの質問に入れる。推奨は、新しい ADR から `docs/adr/` の4桁に移し、古い3本は移して番号を `0001`〜`0003` に読み替える(リンクの張り替えを伴う) |
| `README.md:33` | `bundle install --path vendor/bundle` を案内している。`--path` の旗は Bundler 4.0.18 の `bundle install` の書式(bundle-install(1))にない。`docs/ONBOARDING.md:21` の `bundle config set --local path 'vendor/bundle'` は設定として有効 | 検証コマンドの表を正とし、README と ONBOARDING は表を参照する形に直す(フェイズ0の文書の作業) |

残すべき良い規則と、移す先:

- `frozen_string_literal: true` を全ファイルに付ける(いまは `Gemfile` を含む Ruby のファイルすべてに付いている。確かめた): 雛形の AGENTS.md の「開発フロー」に、Ruby の規約の1項目として足す。リテラルの文字列を凍らせる規則は、Scheme のリテラルの変更不可を実装するときにも前提になる。
- 字下げは空白2つ: `.editorconfig` と RuboCop が正なので、AGENTS.md には「書式は `.editorconfig` と `.rubocop.yml` に従う」とだけ書く。
- `NULL`、`VOID` を直接インスタンス化しない、シンボルは `intern` で作る: いまの構造の知識として `docs/handoff.md` に移す。

## 3. 雛形の AGENTS.md の `<...>` を埋める案

`<言語>` は「Ruby」。言語の欄の `<日本語>` は、いまのファイルが日本語なので日本語を推奨案にする(最初のセッションで確かめる)。

検証コマンドの表の案:

| 用途 | コマンド | 層 | CI で実行 | 確かめたか |
| --- | --- | --- | --- | --- |
| セットアップ | `BUNDLE_FROZEN=true bundle install` | - | 全コミット | `Gemfile.lock` のある写しで確かめた。いまのリポジトリには `Gemfile.lock` がないので、フェイズ0でコミットするまで使えない |
| 単体テスト | `bundle exec rspec` | L1 | 全コミット | 確かめた(274 例、約 28 秒)。`.rspec` がないので、CI と同じく `bundle exec rspec spec/` と書いてもよい |
| Scheme の振る舞いのテスト | なし。フェイズ0で整える | L1 | 全コミット | - |
| 受け入れテスト | `LC_ALL=C.UTF-8 python3 docs/upgrade/common/acceptance/run_acceptance.py --cmd "ruby bin/sucheme" --json acceptance.json all` | L1 | 全コミット | `--no-prelude` の形と `bench` を、同じ `--cmd` の形で走らせて確かめた。表に書くコマンドの形(`--no-prelude`、`--baseline`)は雛形の行に従い、ここの案からは `--cmd` の値だけを使う。`--cmd` に `bundle exec` は要らない(本体は gem に依存しない) |
| 受け入れテストの実行スクリプトのテスト | `python3 -m unittest discover -s docs/upgrade/common/acceptance` | L1 | 全コミット | 確かめた(46 件、4 件は飛ばす) |
| 文書の検査のスクリプトのテスト | `python3 -m unittest discover -s docs/upgrade/common/doccheck` | L1 | 全コミット | キットを置いてから確かめる |
| 文書の検査、Web 版のビルドとテスト | フェイズ1で足す(雛形の表の行) | L1 | フェイズ1から | - |
| 規模を試すテスト | なし。フェイズ0で整える(深い再帰、長いリスト、循環するデータ) | L2 | ready のとき、手動 | - |
| ベンチマーク | `LC_ALL=C.UTF-8 python3 docs/upgrade/common/acceptance/run_acceptance.py --cmd "ruby bin/sucheme" --json bench.json bench` | L3 | 手動 | 確かめた(7 本で約 4 分) |
| リント・フォーマット | `bundle exec rubocop` | L1 | 全コミット | 確かめた。いまは 515 件の指摘で終了コード 1。フェイズ0で `.rubocop.yml` を置いて0件にしてから表に入れる |
| 型チェック | なし | - | - | 型の検査の道具は使っていない。足すなら依存の追加なので ADR |
| ビルド | なし(解釈実行)。構文の検査として `ruby -wc <file>` をファイルごとに走らせる案がある | L1 | 全コミット | 確かめた。`bin/sucheme:93` と `lib/sucheme/evaluator.rb:340` の2件の警告を出すが、警告では終了コードは 0 のまま。1回に1ファイルしか検査しないので、ループかスクリプトが要る |

補足:

- `LC_ALL=C.UTF-8` を付けるのは、実装がソースを符号化の指定なしで読むためである(current-state.md の 4.6)。実装を直したら外してよい。
- 依存のインストールスクリプト: ネイティブ拡張を持つ gem は、入れるときに `extconf.rb` を走らせて C の拡張をビルドする。gem に同梱の RubyGems のプラグイン(`rubygems_plugin.rb`)も、入れたあとの RubyGems の起動で読み込まれうる(推測。公式の文書では確かめていない)。2026-12-11 の解決では `racc` などがこれに当たる(rubocop の依存)。Bundler 4.0.18 の bundle-install(1) と bundle-config(1) には、拡張のビルドを止める設定は見当たらなかった。処理系の本体と受け入れテストは gem を使わないので、受け入れテストのジョブでは `bundle install` を走らせない構成にできる。この扱いを AGENTS.md の「依存とサプライチェーン」に書く。
- Bundler 4.0.18 では `bundle install --frozen` と `--deployment` の旗はない(bundle-install(1) の書式にない)。設定 `frozen`(`BUNDLE_FROZEN`)か `deployment`(`BUNDLE_DEPLOYMENT`)を使う(bundle-config(1))。

## 4. `.claude/settings.json` の `allow` に足す行

```json
"Bash(bundle exec rspec:*)",
"Bash(bundle exec rubocop:*)",
"Bash(bundle check:*)",
"Bash(bundle list:*)",
"Bash(ruby bin/sucheme:*)",
"Bash(ruby -wc:*)",
"Bash(LC_ALL=C.UTF-8 python3 docs/upgrade/common/acceptance/run_acceptance.py:*)"
```

`ask` に足す行(依存とロックファイルを変える操作):

```json
"Bash(bundle install:*)",
"Bash(bundle update:*)",
"Bash(bundle add:*)",
"Bash(bundle remove:*)",
"Bash(bundle lock:*)",
"Bash(gem install:*)"
```

`bundle exec rubocop -a` は作業ツリーのファイルを書き換えるが、Edit と同じ扱いで許可に置いてよい(差分は git で見える)。`bundle install` は、ロックファイルどおりに入れるだけなら害がないが、`BUNDLE_FROZEN` を付け忘れると `Gemfile.lock` を書き換えるので確認に置く。

## 5. `.github/dependabot.yml`

使っているエコシステム:

| エコシステム | 対象 | 備考 |
| --- | --- | --- |
| `bundler` | `/`(`Gemfile`、`Gemfile.lock`) | `Gemfile.lock` をコミットしてから足す。ロックファイルがないと、ロックされた版の更新の PR は作られない(推測) |
| `github-actions` | `/`(`.github/workflows/`) | 2本のワークフロー |

雛形の `templates/dependabot.yml` の `<package-ecosystem>` を `bundler` にし、両方に `cooldown: default-days: 7` を付ける。Dependabot の `cooldown` が `bundler` で働くことは、GitHub の公式の文書で確かめていない(この調査の環境から docs.github.com を読めなかった)。入れる PR で確かめる。

Bundler 自身の待ち期間の設定:

- 名前: `cooldown`(環境変数 `BUNDLE_COOLDOWN`)。公開から指定の日数がたっていない版を解決に使わない。
- 書き方は3つあり、上ほど優先する(Bundler 4.0.18 に付属の bundle-config(1) による)。
  1. コマンドの旗 `--cooldown N`(`install`、`update`、`add`、`outdated`。4.0.18 からは `lock` と `cache` も)
  2. 設定 `bundle config set cooldown N`、または `BUNDLE_COOLDOWN=N`
  3. Gemfile の `source` の引数 `source "https://rubygems.org", cooldown: 7`
- 推奨: Gemfile の `source 'https://rubygems.org'`(`Gemfile:3`)を `source 'https://rubygems.org', cooldown: 7` にする。リポジトリにコミットされ、どの環境でも効く。写しで `bundle lock` と `BUNDLE_FROZEN=true bundle install` が通ることを確かめた。
- 版の条件: `cooldown` は Bundler 4.0.13(2026-06-03)で入った(Bundler 4.0.18 の CHANGELOG)。Ruby 3.3.6 に付属の既定の Bundler は 2.5.22 で、この設定を持たない。古い Bundler が Gemfile の `cooldown:` の引数をどう扱うか(無視するか、誤りにするか)は確かめていない。`Gemfile.lock` の `BUNDLED WITH` を 4.0.13 以上にし、CI で使う Bundler の版をそれに合わせる。
- 注意(bundle-config(1) による): 待ち期間の判定は、gem のサーバが compact index の v2 で版ごとの `created_at` を返すことに頼る。その情報のない版は、待ち期間の外とみなされて解決に使われる。また、ロックファイルにある版は待ち期間の対象から外れる(CHANGELOG の 4.0.15)。待ち期間が効くのは、`bundle lock`、`update`、`add` で版を選び直すときである。

## 6. CI(`.github/workflows/`)

| 規則 | `ci.yml` | `release.yml` |
| --- | --- | --- |
| アクションを SHA で固定し、版をコメントに残す | 守っている(`26`、`29`、`42`、`66`、`69`、`84`、`85` 行。40桁の SHA と `# vX.Y.Z`) | 守っている(`13`、`16`、`25` 行) |
| `permissions` を最小にする | ない。トークンの権限はリポジトリの既定の設定に従う | ない。リリースを作るには `contents: write` が要る |
| `actions/checkout` に `persist-credentials: false` | ない(`26`、`66`、`84` 行) | ない(`13` 行) |

SHA が、コメントに書いた版のタグを指しているかは確かめていない(この調査の環境から GitHub の API を読めなかった)。フェイズ0の PR で、各 SHA とタグの公開日(7日以上前か)を確かめて本文に書く。

直す点:

- `ci.yml` の先頭に `permissions: contents: read` を足す。各 `actions/checkout` に `with: persist-credentials: false` を足す。
- `release.yml` は、ジョブに `permissions: contents: write` だけを与える。`actions/create-release`(`25` 行)は保守が止まっていると記憶しているが、この調査では確かめていない。確かめて、止まっていれば `gh release create` などに置き換える。キットのリリースの決まり(人間が成果物を確かめてから公開する)に合わせ、`draft: false`(`31` 行)を下書きに変える。
- `bundler-cache: true` のあとに `bundle install` をもう一度走らせている(`34-35`、`74-75` 行)。ロックファイルをコミットしたら、`BUNDLE_FROZEN: "true"` を環境に置き、二度目の `bundle install` を消す。
- リント(`89-91` 行)の `continue-on-error: true` を外す(0件にしてから)。
- `benchmark` のジョブ(`62-78` 行)は、Ruby の `Benchmark` で測るだけで、基準も記録もない。受け入れテストの `bench` に置き換えるか、手動の起動(`workflow_dispatch`)に移す。
- 受け入れテストのジョブを足すときの注意:
  - 走らせるのは ubuntu だけにする。受け入れテストの資源の制限(プロセスグループの常駐メモリ)は Linux を前提にしている(`acceptance/README.md`)。
  - ビルドの成果物はない。`--cmd "ruby bin/sucheme"` を、リポジトリの根から走らせる。gem は要らないので、`ruby/setup-ruby` は `bundler-cache` なしでよい。
  - `env: LC_ALL: C.UTF-8` を付ける。
  - 結果の JSON を `actions/upload-artifact`(いまと同じ SHA)で残す。
  - 前置きつきの形はいまは 0 件なので、基準値は `--no-prelude` で取り、CI はその基準値からの後退で判定する。手順と基準値のファイルは `../common/process.md` の「5. 受け入れテストと CI」 に従う。
- 行列(ubuntu、windows、macos × Ruby 3.2、3.3)の扱い: 単体テストは行列のまま残せる。Bundler の `cooldown` を使うなら、どの行でも Bundler 4.0.13 以上を使うようにする。

## 7. フックとスキル

フック(`hooks/block-dangerous-git.sh`、`hooks/protect-config.sh`、`hooks/block-copilot-review.sh`):

- そのまま使える。3つとも `jq` を要する。開発の環境に `jq` があるかを最初のセッションで確かめる(Windows で開発するなら、Git Bash などの `sh` と `jq` が要る)。
- `block-copilot-review.sh` は、GitHub の Copilot へのコードレビューの依頼を止める(`../common/process.md` の「外部のレビュー」)。`settings.json` の雛形どおりに登録する。本物の PR で試さず、`../common/ai/README.md` の3章のとおり JSON を直接流して確かめる。
- `protect-config.sh` が守るファイルに、`Gemfile.lock` と `Gemfile` の `cooldown:` を足すかを検討する。依存の版を変えるのは、人間の承認が要る判断である。足すなら、`Gemfile` の書き換えはすべて確認になる。

スキル:

| スキル | そのまま使えるか | 変える点 |
| --- | --- | --- |
| `acceptance` | `<実行ファイル>` を埋めれば使える | `<実行ファイル>` は `ruby bin/sucheme`。コマンドの前に `LC_ALL=C.UTF-8` を付ける(実装を直すまで) |
| `slice` | 使える | ミューテーションの担当は、道具を足すと依存の追加になる(ADR)。足すまでは、テストの対象の行を手で書き換えて落ちるかを見る形にする |
| `adversarial-review` | 使える | なし |
| `release` | 使える | 版の正は `lib/sucheme/version.rb:4`(`VERSION = '0.1.0'`)。準備の PR で、この行と `CHANGELOG.md` を上げる手順を足す。いまは git のタグがない |
| `session-handoff` | 使える | なし |
| `adr` | 使える | ADR の置き場所(`docs/ADR/` か `docs/adr/`)を決めてから置く(2章) |
| `grill-me` | 使える | なし |
