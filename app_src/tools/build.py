"""data/*.json と template.html から、単体で動く index.html（リポジトリ直下）を生成する。

使い方: python app_src/tools/build.py
"""
import json, random, sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
SRC = Path(__file__).resolve().parent.parent
ROOT = SRC.parent
DOMS = {"S", "R", "P", "C"}


def load(name):
    return json.loads((SRC / "data" / name).read_text(encoding="utf-8"))


def check_question(x, i):
    """問題データの書き間違いを見つける。見つけたら例外で止める。
    id は学習記録のキーなので、一度付けたら変えない（問題を消したら番号は欠番にする）。"""
    where = f"{i + 1} 問目（{x.get('title', '?')}）"
    for k in ("id", "d", "g", "svc", "title", "q", "c", "a", "e"):
        if k not in x:
            raise ValueError(f"{where}: '{k}' がありません")
    if x["d"] not in DOMS:
        raise ValueError(f"{where}: 分野 d は S/R/P/C のどれか（今は {x['d']!r}）")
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


def main():
    # 問題は分野ごとのファイル（data/questions/1_secure.json など）に書き、ファイル名順に読む
    files = sorted((SRC / "data" / "questions").glob("*.json"))
    if not files:
        raise FileNotFoundError("data/questions/*.json がありません")
    raw = [x for f in files for x in json.loads(f.read_text(encoding="utf-8"))]
    cards = load("flashcards.json")
    guide = load("guide.json")
    rng = random.Random(20261128)

    qs = []
    for i, x in enumerate(raw):
        a = check_question(x, i)
        c, a, e = shuffle_choices(x, a, rng)
        qs.append({"id": x["id"], "no": i + 1, "d": x["d"], "g": x["g"], "svc": x["svc"],
                   "title": x["title"], "q": x["q"], "c": c, "a": a, "e": e})
    ids = Counter(q["id"] for q in qs)
    if dup := [k for k, v in ids.items() if v > 1]:
        raise ValueError(f"問題の id が重複しています: {dup}")

    fc = [{"g": g, "t": t, "d": d} for g, t, d in cards]
    terms = Counter(c["t"] for c in fc)
    if dup := [k for k, v in terms.items() if v > 1]:
        raise ValueError(f"暗記カードの用語が重複しています（習得度を用語で記録するため）: {dup}")
    for t in guide:
        if t["d"] not in DOMS:
            raise ValueError(f"guide.json の {t['id']}: 分野 d は S/R/P/C のどれか")

    groups = [g for g, _ in Counter(q["g"] for q in qs).most_common()]
    data = {"questions": qs, "cards": fc, "guide": guide, "groups": groups}
    js = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    tpl = (SRC / "template.html").read_text(encoding="utf-8")
    if "/*__DATA__*/null" not in tpl:
        raise ValueError("template.html にデータの差し込み位置 /*__DATA__*/null がありません")
    out = ROOT / "index.html"
    out.write_text(tpl.replace("/*__DATA__*/null", js), encoding="utf-8")

    print("問題数:", len(qs), "分野:", dict(Counter(q["d"] for q in qs)),
          "複数選択:", sum(len(q["a"]) > 1 for q in qs))
    print("正解の位置:", dict(sorted(Counter(v for q in qs for v in q["a"]).items())))
    print("カード:", len(fc), " 要点解説:", len(guide), " 出力:", out, f"({out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
