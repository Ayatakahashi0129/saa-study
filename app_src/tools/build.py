"""data/*.json と template.html から、単体で動く index.html（リポジトリ直下）を生成する。

使い方: python app_src/tools/build.py
"""
import json, random, re, sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
SRC = Path(__file__).resolve().parent.parent
ROOT = SRC.parent
DOMS = {"S", "R", "P", "C"}
# クラウドプラクティショナー（CLF-C02）の4分野。入門の問題（data/clf.json）だけが使う
CDOMS = {"C1", "C2", "C3", "C4"}
# 図のアイコンの名前は template.html の DGI から読む（書き間違いをビルドで止めるため）
ICONS = set(re.findall(r"^  (\w+):\s*`", (SRC / "template.html").read_text(encoding="utf-8").split("const DGI = {")[1].split("\n};")[0], re.M))
assert len(ICONS) >= 30, f"template.html の DGI からアイコン名を読めません: {ICONS}"


def load(name):
    return json.loads((SRC / "data" / name).read_text(encoding="utf-8"))


def check_question(x, i, doms=DOMS):
    """問題データの書き間違いを見つける。見つけたら例外で止める。
    id は学習記録のキーなので、一度付けたら変えない（問題を消したら番号は欠番にする）。"""
    where = f"{i + 1} 問目（{x.get('title', '?')}）"
    for k in ("id", "d", "g", "svc", "title", "q", "c", "a", "e"):
        if k not in x:
            raise ValueError(f"{where}: '{k}' がありません")
    if x["d"] not in doms:
        raise ValueError(f"{where}: 分野 d は {'/'.join(sorted(doms))} のどれか（今は {x['d']!r}）")
    a = x["a"] if isinstance(x["a"], list) else [x["a"]]
    n = len(x["c"])
    if len(a) == 1 and n != 4:
        raise ValueError(f"{where}: 1つ選ぶ問題の選択肢は4つ（今は {n} 個）")
    if len(a) > 1 and n != 5:
        raise ValueError(f"{where}: 複数選ぶ問題の選択肢は5つ（今は {n} 個）")
    if len(set(a)) != len(a) or not all(0 <= v < n for v in a):
        raise ValueError(f"{where}: 正解 a の番号がおかしい（{x['a']!r}）")
    return a


def shuffle_choices(x, a, rng):
    """正解の位置が偏らないよう選択肢を並べ替え、解説の「A：」「B・C：」の記号も付け替える。"""
    keys = "ABCDE"
    perm = list(range(len(x["c"])))
    rng.shuffle(perm)                       # perm[新位置] = 元の位置
    new_of = {old: new for new, old in enumerate(perm)}
    remap = lambda s: "・".join(sorted(keys[new_of[keys.index(k)]] for k in s.split("・")))
    exp_head, exp_ch = [], []
    for line in x["e"]:
        head, sep, body = line.partition("：")
        if sep and head and all(k in keys for k in head.split("・")):
            exp_ch.append(remap(head) + "：" + body)
        else:
            exp_head.append(line)
    exp_ch.sort(key=lambda l: l[0])
    return [x["c"][o] for o in perm], sorted(new_of[v] for v in a), exp_head + exp_ch


def build_questions(raw, doms, rng):
    out = []
    for i, x in enumerate(raw):
        a = check_question(x, i, doms)
        c, a, e = shuffle_choices(x, a, rng)
        out.append({"id": x["id"], "no": i + 1, "d": x["d"], "g": x["g"], "svc": x["svc"],
                    "title": x["title"], "q": x["q"], "c": c, "a": a, "e": e})
    return out


def main():
    # 問題は分野ごとのファイル（data/questions/1_secure.json など）に書き、ファイル名順に読む
    files = sorted((SRC / "data" / "questions").glob("*.json"))
    if not files:
        raise FileNotFoundError("data/questions/*.json がありません")
    raw = [x for f in files for x in json.loads(f.read_text(encoding="utf-8"))]
    cards = load("flashcards.json")
    guide = load("guide.json")
    rng = random.Random(20261128)

    qs = build_questions(raw, DOMS, rng)
    # 入門（CLF 範囲）の問題。SAA の問題の並べ替え結果を変えないよう、乱数は別にする
    clf = build_questions(load("clf.json"), CDOMS, random.Random(20261219))
    ids = Counter(q["id"] for q in qs + clf)
    if dup := [k for k, v in ids.items() if v > 1]:
        raise ValueError(f"問題の id が重複しています: {dup}")

    fc = [{"g": g, "t": t, "d": d} for g, t, d in cards]
    terms = Counter(c["t"] for c in fc)
    if dup := [k for k, v in terms.items() if v > 1]:
        raise ValueError(f"暗記カードの用語が重複しています（習得度を用語で記録するため）: {dup}")
    for t in guide:
        if t["d"] not in (CDOMS if t.get("ch") == 0 else DOMS):
            raise ValueError(f"guide.json の {t['id']}: 分野 d は S/R/P/C（第0章は C1〜C4）のどれか")
        if t.get("ch") not in range(0, 6) or not str(t.get("sec", "")).startswith(f"{t.get('ch')}-"):
            raise ValueError(f"guide.json の {t['id']}: 章 ch（0〜5）と節 sec（例 \"2-3\"）が必要")
        for blk in t["b"]:
            # blk[5] はスマホ幅で代わりに出す図（あれば）
            if blk[0] == "svg" and (bad := [it[3] for it in blk[3] + (blk[5][2] if len(blk) > 5 else []) if it[0] == "icon" and it[3] not in ICONS]):
                raise ValueError(f"guide.json の {t['id']}: 図のアイコンの名前が違います: {bad}（使える名前: {' '.join(sorted(ICONS))}）")
    if dup := [k for k, v in Counter(t["id"] for t in guide).items() if v > 1]:
        raise ValueError(f"guide.json の id が重複しています: {dup}")

    groups = [g for g, _ in Counter(q["g"] for q in qs).most_common()]
    data = {"questions": qs, "clf": clf, "cards": fc, "guide": guide, "groups": groups}
    tpl = (SRC / "template.html").read_text(encoding="utf-8")
    if "/*__DATA__*/null" not in tpl:
        raise ValueError("template.html にデータの差し込み位置 /*__DATA__*/null がありません")
    embed = lambda d: tpl.replace("/*__DATA__*/null",
                                  json.dumps(d, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"))

    out = ROOT / "index.html"
    out.write_text(embed(data), encoding="utf-8")
    print("問題数:", len(qs), "分野:", dict(Counter(q["d"] for q in qs)),
          "複数選択:", sum(len(q["a"]) > 1 for q in qs))
    print("入門の問題:", len(clf), "分野:", dict(sorted(Counter(q["d"] for q in clf).items())),
          "複数選択:", sum(len(q["a"]) > 1 for q in clf))
    print("正解の位置:", dict(sorted(Counter(v for q in qs for v in q["a"]).items())))
    print("カード:", len(fc), " 要点解説:", len(guide), " 出力:", out, f"({out.stat().st_size // 1024} KB)")

    # 参考書の演習問題（data/book/、Git に入れない）があれば、それを入れたローカル版も作る
    book = load_book()
    if book:
        public = out.read_text(encoding="utf-8")
        if leaked := [b["id"] for b in book if b["q"][:40] in public or any(e[:40] in public for e in b["e"])]:
            raise ValueError(f"公開版 index.html に参考書の文章が入っています: {leaked}")
        local = ROOT / "index.local.html"
        local.write_text(embed({**data, "book": book}), encoding="utf-8")
        print("参考書の演習問題:", len(book), "問（章ごと:", dict(sorted(Counter(b["ch"] for b in book).items())),
              "） ローカル版:", local)


def load_book():
    """参考書の演習問題を、テンプレートで出題できる形に整える。選択肢は解説が記号で
    参照しているので並べ替えない。notes.json（独自の補足）があれば解説の最後に足す。"""
    path = SRC / "data" / "book" / "book.json"
    if not path.exists():
        return []
    notes_path = SRC / "data" / "book" / "notes.json"
    notes = json.loads(notes_path.read_text(encoding="utf-8")) if notes_path.exists() else {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    if unknown := set(notes) - {b["id"] for b in raw}:
        raise ValueError(f"notes.json に存在しない問題の id があります: {sorted(unknown)}")
    out = []
    for i, b in enumerate(raw):
        if b["d"] not in DOMS or not all(0 <= v < len(b["c"]) for v in b["a"]):
            raise ValueError(f"book.json の {b['id']}: 分野か正解の番号がおかしい")
        note = [f"📝 補足（現在の仕様）：{notes[b['id']]}"] if b["id"] in notes else []
        out.append({"id": b["id"], "no": b["id"][1:].replace("_", "-"), "d": b["d"], "ch": b["ch"],
                    "g": f"参考書 第{b['ch']}章", "svc": f"{b['sec']} {b['st']}",
                    "title": b["q"][:36] + ("…" if len(b["q"]) > 36 else ""),
                    "q": b["q"], "c": b["c"], "a": b["a"], "e": b["e"] + note, "bk": 1})
    return out


if __name__ == "__main__":
    main()
