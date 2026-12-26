# KouRoute

[English](README.en.md)

KiCadで設計する基板の、配線を自動で行う小さな道具です。

KiCadでの基板づくりは、「回路図を描く」「基板の上に部品を並べる」「部品どうしを銅の線でつなぐ（配線）」の順に進みます。KouRouteが受け持つのは、最後の配線です。

1. **KiCadで用意する**: 部品を並べ、基板の外形を描いて保存します。まだつながっていないパッドの間には、細い線（ラッツネスト）が見えています。この基板は、名前の終わりが `.kicad_pcb` のファイルに入っています。
2. **KouRouteを動かす**: そのファイルを指定して、命令を1つ実行します。KouRouteが線を引き、KiCadのDRC（線が近すぎないか、つながっていない所がないかなどの検査）までかけます。
3. **KiCadで確かめる**: 配線した基板が、別のファイルとしてできます。KiCadで開いて確かめ、必要なら手で直します。元のファイルは変わりません。

初めての方は、付属の[見本の基板](#使い方)ですぐに試せます。自分の基板で使う前にKiCadで済ませることは、[自分の基板で使うとき](#自分の基板で使うとき)にあります。

![4層の見本を配線した結果](docs/images/demo_4layer.svg)

見本の基板（34×26mm、4層、47ネット）の結果です。116か所の未接続が、未接続0・DRCエラー0になりました。配線からDRCまで約4秒です。

## できること

- **配線**: すべてのネットを、混雑を譲り合わせる方法（PathFinder）とA*探索で引く
- **面への接続**: GNDなどの面で受けるネットは、各パッドの近くにビアを打って内層の面へ落とす
- **確認と直し**: KiCadのDRCをかけ、違反した線だけを消して引き直す
- **続きから配線**: `--keep-tracks` を付けると、いまある配線を残して、足りない分だけ引く
- **設計ルール**: 外形、層、ネットクラス、間隔は `.kicad_pcb` と `.kicad_pro` から読む。変えたい所だけ設定ファイルに書く

## 入れ方

必要なもの:

- KiCad 10以降（`kicad-cli` を使います）。KiCad 7〜9でも、Pythonの `pcbnew` があれば動くように作ってあります
- Python 3.8以降と numpy
- Cコンパイラ（gcc、clangなど）と make

このリポジトリを手元に置いて、次を実行します。ビルド、自己診断、見本2枚の配線までを続けて行い、最後に `OK` か `NG` を出します。

```
cd KouRoute
python3 -m venv venv
venv/bin/pip install numpy
PYTHON=venv/bin/python sh tests/try.sh
```

- **macOS**: `cc` と `make` がなければ、先に `xcode-select --install` を実行します。`kicad-cli` は `/Applications/KiCad` の中から自動で見つけます。
- **ほかの場所のKiCad**: `KICAD_CLI=/path/to/kicad-cli` で指定します。11の開発版と10を並べて入れているときも、これで選べます。

以下の例の `python3` は、numpyの入ったPython（上の手順なら `venv/bin/python`）に読み替えてください。

### KiCadの版と、確かめた範囲

2026年12月26日の時点です。

| KiCad | DRCと銅箔の流し込み | 確かめたこと |
|---|---|---|
| 11の開発版（2026年12月25日のnightly、`11.0.0-rc1-489-ged28852a11`） | `kicad-cli` | macOS 27で、自己診断と見本2枚の配線が最後まで通った。RC1そのものと正式版では未確認 |
| 10（安定版の最新。[10.0.9は2026年12月12日に公開](https://www.kicad.org/blog/2026/12/KiCad-10.0.9-Release/)） | `kicad-cli` | 10.0.9（macOS 27）で、自己診断と見本2枚の配線が最後まで通った |
| 8、9 | `pcbnew` | 未確認 |
| 7 | `pcbnew` | 7.0.11（Ubuntu 24.04）で、見本2枚とKouESCの難しい例を最後まで動かした |

- 見本2枚は、7・10・11のどれでも未接続0・DRCエラー0で、線とビアの数も同じでした。KouESCの難しい例は、10と11ではまだ試していません。
- KiCad 11は、10とは別の場所に入れて試しました。このときは `KICAD_CLI` に11の `kicad-cli` を指定します。指定しないと、いつもの場所の10が使われます。
- `pcbnew` のPythonモジュールは、[KiCad 11でなくなる予定](https://dev-docs.kicad.org/en/apis-and-binding/pcbnew/)です。そのためKouRouteは、基板ファイルを自分で読み書きし、10以降では `pcbnew` を使いません。
- Windowsと、LinuxのKiCad 10・11ではまだ試していません。動いた、動かなかったの報告を歓迎します。

## 使い方

```
python3 kouroute route examples/demo_4layer.kicad_pcb -c examples/demo_4layer.json
```

元の基板は書き換えません。見本の基板は `examples/make_demo.py` で作った架空の回路です。同じ場所に次のファイルができます。

| ファイル | 中身 |
|---|---|
| `demo_4layer_routed.kicad_pcb` | 配線した基板 |
| `demo_4layer_routed_drc.json` | KiCadのDRCの報告 |
| `demo_4layer_routed.svg` | 全層の図 |
| `demo_4layer_routed_result.json` | 未接続、エラー、線、ビアの数 |
| `demo_4layer_routed_kouroute/` | 途中のファイルと記録（消してよい） |

未接続と配線のエラーが0なら終了コードは0、残れば1です。

### 自分の基板で使うとき

先に、KiCadで次を済ませます。

1. 回路図を描き、PCBエディターの **ツール → 回路図から基板を更新** で、部品とそのつながりを基板に取り込みます。
2. 部品を並べます。線は引かなくてかまいません。
3. `Edge.Cuts` レイヤーに、基板の外形を切れ目のない線で描きます。
4. **ファイル → 基板の設定** で、線の太さや間隔などの設計ルールとネットクラスを決めます。
5. 保存します。基板ファイル（`.kicad_pcb`）と、設計ルールの入ったプロジェクトファイル（`.kicad_pro`）は、同じフォルダに置いたままにします。

次に、KouRouteを動かします。

```
python3 kouroute route 基板の名前.kicad_pcb -c 設定ファイルの名前.json
```

- **設定ファイル**: 4層以上でGNDなどの面を使うときは、そのネットと層を書きます（下の「設定」）。2層なら `-c` から後ろを省いてもかまいません。
- **すでに引いた線**: そのままだと消して引き直します。残したいときは `--keep-tracks` を付けます。

`基板の名前_routed.kicad_pcb` ができるので、KiCadで開いて確かめます。

ほかの命令:

```
python3 kouroute drc BOARD.kicad_pcb              # DRCだけ
python3 kouroute render BOARD.kicad_pcb OUT.svg   # 図だけ
```

## 設定

よく使うのは次の3つです。全部の項目は [docs/settings.md](docs/settings.md) にあります。

```json
{
  "planes": {"GND": "In1.Cu"},
  "net_rules": [
    {"nets": ["VBAT", "+5V"], "width": 0.5, "clearance": 0.2},
    {"nets": "+3V3", "width": 0.25, "retry_width": 0.15}
  ],
  "pours": [{"net": "GND", "layers": ["F.Cu", "B.Cu"]}]
}
```

- `planes`: 面で受けるネットと、その層
- `net_rules`: ネットごとの太さや間隔。`retry_width` は、太い線で届かなかった所を細く引き直すときの幅
- `pours`: 配線のあとに流し込むゾーン

## 仕組み

![繰り返しで重なりが消えていく様子](docs/images/negotiation.svg)

最初は重なりを許して全部の線を最短で引きます。重なった場所（黄色）ほど値段を上げて引き直すと、ほかに道がある線が譲り、最後に重なりがなくなります。詳しくは [docs/how-it-works.md](docs/how-it-works.md) にあります。

## 実績

数字はどれも、KiCadのDRCで数えたものです。

| 基板 | 層 | ネット | 未接続（前→後） | DRCエラー | 時間 |
|---|---|---|---|---|---|
| 見本 `demo_2layer`（30×22mm） | 2 | 17 | 31→0 | 0 | 約1秒 |
| 見本 `demo_4layer`（34×26mm） | 4 | 47 | 116→0 | 0 | 約4秒 |
| [難しい例 `kouesc_hard`](examples/kouesc_hard/README.md)（45×61.5mm、モータ4個用の制御基板の部品配置） | 6 | 191 | 499→0 | 0 | 約6分50秒 |

> **`kouesc_hard` は動作未確認で、製造用のデータではありません。** 作者が設計中のKouESCの部品配置から、線と銅箔を外したものです。大きな電流の通り道は入っていません。このまま発注したり、モータや電池をつないだりしないでください。

- 上の数字は、KiCad 7.0.11で動かしたときのものです。KouESCの部品の配置は、前の版で配線しながら手直ししたものです。
- KouRouteの前の版は、作者のフライトコントローラーKouFC（4層）とKouESC（6層）の設計に使いました。どちらも最後は未接続0・DRCエラー0になりましたが、途中で配置の手直しや、足りない所の個別の修正が入っています。
- KouESCを4層で配線する試みは、28か所の未接続が残り、6層に変えました。
- **どの基板も、まだ実物を作って動かしていません。** 確かめたのはDRCまでです。

## 限界

- 差動ペアと長さ合わせはしません。USBやカメラなどの高速な線は、手で引いて `--keep-tracks` で残してください。
- 電流は考えません。大きな電流の通り道は、先にゾーンや太い線で作ってください。
- 部品の置き方は変えません。未接続が減らないときは、混んでいる所の部品を動かすほうが効きます。
- ビアは全層を貫くものだけです。
- 線の位置は0.05mmの格子に乗ります。
- カスタムルール（`.kicad_dru`）は、引くときには読みません。最後のDRCでは効くので、違反した線は消して引き直します。
- KiCad 5までの古い形式、拡大・縮小したフットプリント、銅箔層の楕円には対応していません。
- 大きい基板では時間がかかります。

自動配線の結果は、発注の前に必ず自分の目で確かめてください。

## 参考文献

- L. McMurchie, C. Ebeling, "PathFinder: A Negotiation-Based Performance-Driven Router for FPGAs", FPGA '95, 1995. [doi:10.1145/201310.201328](https://doi.org/10.1145/201310.201328)
- P. E. Hart, N. J. Nilsson, B. Raphael, "A Formal Basis for the Heuristic Determination of Minimum Cost Paths", 1968. [doi:10.1109/TSSC.1968.300136](https://doi.org/10.1109/TSSC.1968.300136)
- C. Y. Lee, "An Algorithm for Path Connections and Its Applications", 1961. [doi:10.1109/TEC.1961.5219222](https://doi.org/10.1109/TEC.1961.5219222)

## ライセンス

[MIT](LICENSE)。作者: こうへい

`examples/kouesc_hard` の基板に入っているKiCad公式ライブラリのフットプリントは、[KiCadのライブラリのライセンス](https://www.kicad.org/libraries/license/index.html)（CC-BY-SA 4.0と、設計に使うときの例外）に従います。

KiCad本体は含みません。KiCadは [GPLv3以降](https://www.kicad.org/about/licenses/) の別のソフトウェアで、KouRouteは手元のKiCadの `kicad-cli`（7〜9ではPythonモジュール）を呼び出します。KiCadは、公式リポジトリに載せるPythonプラグインに [GPLと両立するオープンソースライセンス](https://dev-docs.kicad.org/en/addons/) を求めています。

KouRouteはKiCadプロジェクトの公式の道具ではありません。
