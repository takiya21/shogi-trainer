# 実戦から次の一手

自分の将棋の棋譜をUSIエンジンで解析し、「次の一手」と「詰み」の問題を作って、ブラウザで解けるサイトにする。

## 使い方

`config.local.toml` を作り、棋譜の中での自分の名前を書く(Gitには入らない)。

```toml
[player]
names = ["自分の対局者名"]
```

```bash
.venv/bin/python -m shogi_trainer kifu/対局.kif
```

- 出力は `out/`。名前で判定できないときは `--side sente` か `--side gote` を付ける
- 基準、思考時間、エンジンは `config.toml` で変える
- 環境の作り直し: `python3 -m venv .venv && .venv/bin/pip install cshogi==1.3.4 pytest`
- テスト: `.venv/bin/python -m pytest -q`

## 問題を増やしてサイトで解く

```bash
.venv/bin/python -m shogi_trainer.batch /mnt/c/Data/shogi/kifu --scan-ms 2000   # 未解析の棋譜をまとめて解析し、site/problems.json も更新
python3 -m http.server 18473 --bind 127.0.0.1 -d site              # http://localhost:18473/
```

- 1局ごとに保存するので、途中で止めても同じコマンドで続きから再開できる。1局だけなら `python -m shogi_trainer 棋譜` の後に `python -m shogi_trainer.site_data`
- `main` に push すると、テストの後に `site/` だけが GitHub Pages に公開される
- `判定不能` の詰みは出題しない。棋譜全体、日付、名前はサイトに載せない
- 解答の記録はブラウザの中(localStorage)だけに残る。間違えるとすぐ復習に入り、正解すると1日・3日・7日後に再出題
- サイトのテスト: `npm test`

## スマホで研究する

PCのエンジンで読み続け、スマホのブラウザに評価値と読み筋を出す。

```bash
.venv/bin/python -m shogi_trainer.study      # http://localhost:18480/
```

- 待ち受けはこのPCの中だけ。スマホからは、両方にTailscaleを入れ、PCのPowerShellで `tailscale serve --bg 18480` を実行して、表示された `https://….ts.net` を開く。自分のTailscaleに入っている機器だけがつながる
- 棋譜を開くと、全体の評価値グラフが出る。押すかなぞると、その局面へ移る。`batch` で解析済みの棋譜はすぐ、ほかはその場で1局面0.5秒ずつ調べて作る
- 画面を開いている間だけ読む。閉じるか別の画面で開くと止まり、1局面は10分で読み終える
- 開いた棋譜(平手、10手以上)から「この棋譜から問題を作る」で問題を作れる。解析はPCで続くので、画面を閉じてもよい。棋譜は相手の名前を「相手」に変えて、棋譜のフォルダに保存する
- できた問題は「公開サイトに載せる」を押すまで公開しない。押すと `site/problems.json` だけをコミットしてpushする
- 研究サイトの一番下の「実戦から次の一手」ボタンで問題サイトを開いたブラウザでは、問題サイトの解説に「この局面を研究サイトで調べる」が出る
- エンジンは `config.toml` の `engine.use` で変える。`batch` の解析と同時に使うと、どちらも遅くなる

## 決めごと

- `game.evals`、`played`、`candidates` の評価値はすべて**自分から見た値**。`evals[i]` は i 手指した後の局面
- 悪手は評価値の差ではなく、勝率に直した差で判定する。大差の局面や終盤も対象。詰みを逃した手は、勝率の低下が小さくても問題にする
- 次の一手は、解析の上位3手のうち、最善手との勝率の差が15ポイント未満の手を正解にする(`site/judge.js` の `MAX_DROP`)。最善手でも勝率が低い局面(`min_best_winrate` 未満)は出題しない
- 詰みの分類
  - `tsume`: 余詰なし・駒余りなし。最終手余詰と成・不成の違いは `minor_duals` に記録するだけ
  - `real_mate`: 詰むが、余詰か駒余りがある
  - `undetermined`: 手数・探索量の上限を超えた、または合駒が無駄合か判定できない
- 不要な盤上の駒(詰みに無関係な駒)があるかは判定しない
- 対局者名と元のファイル名は出力しない

## エンジン

`C:\Data\shogi\engines\` に置き、WSLから起動する(このフォルダには入れない)。

| 名前 | 入手元 | ライセンス |
|---|---|---|
| やねうら王 V8.30 | https://github.com/yaneurao/YaneuraOu/releases/tag/v8.30git | GPL-3.0 |
| 水匠5 | https://github.com/yaneurao/YaneuraOu/releases/tag/suisho5 | 配布ページに記載なし。再配布しない |
| cshogi 1.3.4 | PyPI | GPL-3.0 |
| 佑字 肅(駒と見出しの書体。使う文字だけを `site/font/` に収録) | https://github.com/Kinutafontfactory/Yuji | SIL OFL 1.1 |

## 解説に出る情報

- 次の一手は、答えたあと盤のすぐ下で、最善手・別の候補・自分の手の読み筋と、実際の棋譜の続きを並べられる(どれも最大11手)
- 「ランダム出題」を入れると、選んでいる種類の中から順不同で出す。ひと回りするまで同じ問題は出ない。設定はブラウザに残る
- 評価値と勝率は、問題を解く側から見た値。次の一手は候補を比べた30秒の解析、詰みは全局面を調べたときの短い解析の値
- 選び方の基準が変わると結果の `version` が上がる。`batch` は古い結果を見つけると、全局面の解析は使い回し、新しく対象になった局面だけを調べて選び直す
- `batch` は1局終わるごとに `site/problems.json` を更新する
