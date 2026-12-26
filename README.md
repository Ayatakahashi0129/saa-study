# AWS SAA 試験対策

AWS 認定ソリューションアーキテクト – アソシエイト（SAA-C03）の勉強用サイトです。AWS をはじめて学ぶ人のために、クラウドプラクティショナー（CLF-C02）の範囲を「入門」として収録しています。

公開ページ：https://ayatakahashi0129.github.io/saa-study/

## できること

| 機能 | 内容 |
|---|---|
| 入門 | 第0章の要点解説、CLF の4分野に沿った問題、CLF 形式の模擬試験（65問・90分・合格ライン700点） |
| SAA の問題 | 4分野（セキュリティ・信頼性・性能・コスト）の問題、SAA 形式の模擬試験、苦手な問題の復習 |
| 要点解説 | 第0〜5章のトピックを図と表で解説し、関連する問題をすぐ解ける |
| 暗記カード・用語集 | 用語をカードで覚え、用語集で検索する |
| 記録 | 分野別の正答率と、これまでの模擬試験の結果 |

学習記録はブラウザに保存されます。Google アカウントでログインすると、Firebase（Firestore）を通じて複数の端末で同期できます。

## 構成

```
index.html               公開版（ビルドで作る。GitHub Pages がこのファイルを配信する）
sw.js                    オフライン対応（PWA）の Service Worker
manifest.webmanifest     ホーム画面に追加したときの名前・アイコン・表示方法
icon-192.png             アイコン（192px）
icon-512.png             アイコン（512px）
apple-touch-icon.png     iPhone/iPad のホーム画面用アイコン（180px）
app_src/
  template.html          画面とロジック（HTML・CSS・JavaScript）
  data/
    questions/*.json     SAA の問題（分野ごと）
    clf.json             入門（CLF 範囲）の問題
    guide.json           要点解説（図のデータを含む）
    flashcards.json      暗記カード・用語集
  tools/
    build.py             data と template から index.html を作る
    parse_book.py        手持ちの参考書 PDF から演習問題を取り出す（ローカル用）
  firestore.rules        Firestore のセキュリティルール
```

## ビルド

Python 3.8 以上が必要です（3.10 で確認）。

```
python app_src/tools/build.py
```

`app_src/data/` の JSON と `template.html` から、単体で動く `index.html` を作ります。ビルドのときに、次のような誤りを見つけると止まります。

- 問題・トピックの id の重複、分野や章の値の誤り
- 暗記カードの用語の重複
- 図で使うアイコンの名前の書き間違い

選択肢の並び順は、決まった乱数で混ぜます。問題の id は学習記録の鍵なので変えないでください。

## オフラインで使う

PWA として作ってあります。一度オンラインで公開ページを開くと、`sw.js` が本体（`index.html`）を端末に保存し、次からは通信がなくても入門・問題・要点解説・暗記カード・用語集・模擬試験・記録が使えます。学習記録はもともとブラウザ（localStorage）に保存されるので、オフラインで解いた分もそのまま残ります。ホーム画面に追加すると、アプリのように全画面で開けます。

オンラインが必要なのは、Google ログイン、端末間の同期、参考書の演習問題、外部リンクだけです。オフライン中は画面の上にその旨が出ます。

本体を更新したときは、オンラインで開いたときに裏で新しい版を取りに行き、「新しい版があります」と表示します。再読み込みすると切り替わります。`sw.js` 自体を変えたときは、`sw.js` の `VERSION` を上げてください。

## ローカルで確認する

```
python -m http.server 8766 --directory .
```

ブラウザで http://localhost:8766/ を開きます。ログインと同期は、Firebase に登録したドメイン（GitHub Pages など）でだけ動きます。

## 参考書の扱い

問題と解説の文章は独自に書いています。参考書の文章や図はリポジトリに入れません。

- 参考書の PDF（`*.pdf`）、そこから取り出した演習問題（`app_src/data/book/`）、それを含むローカル版（`index.local.html`）は `.gitignore` で除外しています。
- 演習問題は Firestore の `book/` に保存し、所有者だけが読めるようにしています（`firestore.rules`）。
- ビルドは、公開版の `index.html` に演習問題の文章が混ざっていないかを確かめ、混ざっていれば止まります。
