"""手持ちの参考書PDFから節ごとの演習問題を取り出して data/book/book.json に書く。

書籍由来の文章を含むので、出力先 data/book/ は Git に入れない（.gitignore）。
公開版には入れず、ローカル版から Firestore の book/{章} に保存して本人だけが読む。

使い方: python app_src/tools/parse_book.py <参考書PDFのパス>
必要: pip install pymupdf
"""
import json
import re
import sys
from pathlib import Path

import pymupdf

SRC = Path(__file__).resolve().parent.parent
OUT = SRC / "data" / "book" / "book.json"

# 章ごとの分野。第1章（サービス概要）は節ごとに決める
CH_DOM = {2: "S", 3: "R", 4: "P", 5: "C"}
CH1_DOM = {"1-1": "R", "1-2": "P", "1-3": "S", "1-4": "P", "1-5": "C",
           "1-6": "P", "1-7": "P", "1-8": "R", "1-9": "S"}

SEC_RE = re.compile(r"^(\d)-(\d+) (.+)$")
LETTER_RE = re.compile(r"^([A-F])\.?$")


def clean_page(text: str) -> list[str]:
    """ページ番号・柱（節名）・縦書きの章タブ・末尾の問題番号を除く。
    PDFのフォントの都合で「鍵」が「伴」として取り出されるので直す（「伴う」「伴い」は残す）。"""
    text = re.sub(r"伴(?![うい])", "鍵", text)
    lines = [l.rstrip() for l in text.split("\n")]
    if lines and lines[0].strip().isdigit():
        lines = lines[1:]
    if lines and re.match(r"^\d-\d+　", lines[0].strip()):
        lines = lines[1:]
    if len(lines) >= 3 and lines[0].strip() == "第" and lines[1].strip().isdigit() and lines[2].strip() == "章":
        lines = lines[3:]
        if lines and lines[0].strip() == "AWS":
            lines = lines[1:]
        while lines and len(lines[0].strip()) == 1 and not lines[0].strip().isascii():
            lines = lines[1:]
    while lines and (lines[-1].strip().isdigit() or not lines[-1].strip()):
        lines = lines[:-1]
    return lines


def join_lines(lines: list[str]) -> str:
    return "".join(l.strip() for l in lines).strip()


def width(s: str) -> float:
    return sum(0.5 if ch.isascii() else 1 for ch in s.strip())


def split_choice_tail(lines: list[str]) -> tuple[list[str], list[str]]:
    """空行なしで次の問題が続くとき、最後の選択肢と次の問題文の境目を行幅で推定する。
    選択肢は行末まで埋まっているときだけ次の行に折り返す。"""
    n = 1
    while n < len(lines) and width(lines[n - 1]) >= 25:
        n += 1
    return lines[:n], lines[n:]


def parse_questions(lines: list[str]) -> list[dict]:
    qs: list[dict] = []          # {"stem": [行], "ch": [[行]]}
    cur = {"stem": [], "ch": []}
    gap = False
    for l in lines:
        s = l.strip()
        if not s:
            gap = True
            continue
        m = LETTER_RE.match(s)
        if m:
            letter = m[1]
            if letter == "A" and cur["ch"]:
                # 空行なしで次の問題の選択肢が始まった
                keep, stem = split_choice_tail(cur["ch"][-1])
                cur["ch"][-1] = keep
                qs.append(cur)
                cur = {"stem": stem, "ch": []}
            elif letter != "A" and not cur["ch"] and qs and cur["stem"]:
                # ページをまたいだ選択肢の続きを問題文と誤認していた
                qs[-1]["ch"][-1] += cur["stem"]
                cur = qs.pop()
            if chr(65 + len(cur["ch"])) != letter:
                raise ValueError(f"選択肢の記号が連番でない: {letter} / {join_lines(cur['stem'])[:60]}")
            cur["ch"].append([])
        elif cur["ch"] and gap:
            qs.append(cur)
            cur = {"stem": [l], "ch": []}
        elif cur["ch"]:
            cur["ch"][-1].append(l)
        else:
            cur["stem"].append(l)
        gap = False
    qs.append(cur)
    out = []
    for q in qs:
        if not q["ch"] or not q["stem"]:
            raise ValueError(f"問題文か選択肢が欠けている: {join_lines(q['stem'])[:60]}")
        out.append({"q": join_lines(q["stem"]), "c": [join_lines(c) for c in q["ch"]]})
    return out


def split_exp(lines: list[str]) -> list[str]:
    """解説を段落に分ける（選択肢ごとの説明と「したがって」で改段）。"""
    paras: list[list[str]] = []
    for l in lines:
        s = l.strip()
        if not s:
            continue
        if not paras or re.match(r"^([A-F](の|、|と|は)|したがって)", s):
            paras.append([s])
        else:
            paras[-1].append(s)
    return ["".join(p) for p in paras]


def parse_answers(lines: list[str]) -> dict[int, dict]:
    out: dict[int, dict] = {}
    cur = None
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        nxt = lines[i + 1].strip() if i + 1 < len(lines) else ""
        # 書籍の誤植で番号が重複することがある（2-4節の「3」が2回）ので、直前と同じ番号も次の問題とみなす
        if s.isdigit() and re.fullmatch(r"[A-F](、[A-F])*", nxt) and int(s) in (len(out) + 1, len(out)):
            cur = {"a": [ord(x) - 65 for x in nxt.split("、")], "e": []}
            out[len(out) + 1] = cur
            i += 2
            continue
        if lines[i].startswith("\u3000"):
            break   # 全角スペースで始まる段落は解答の後ろのコラム（解説の段落は字下げしない）
        if cur is not None:
            cur["e"].append(lines[i])
        i += 1
    return {n: {"a": v["a"], "e": split_exp(v["e"])} for n, v in out.items()}


def main(pdf: Path) -> None:
    doc = pymupdf.open(pdf)
    toc = doc.get_toc()
    secs = []
    for lv, title, page in toc:
        m = SEC_RE.match(title.replace("　", " ")) if lv == 2 else None
        if m:
            secs.append((int(m[1]), int(m[2]), m[3], page))
    ends = [s[3] for s in secs[1:]] + [next(p for lv, t, p in toc if t == "索引")]
    result = []
    for (ch, no, title, start), end in zip(secs, ends):
        lines = [l for p in range(start, end) for l in clean_page(doc[p - 1].get_text()) + [""]]
        stripped = [l.strip() for l in lines]
        if "演習問題" not in stripped:
            print(f"演習問題なし: {ch}-{no} {title}", file=sys.stderr)
            continue
        qs_at = stripped.index("演習問題")
        an_at = stripped.index("解答", qs_at)
        qs = parse_questions(lines[qs_at + 1:an_at])
        ans = parse_answers(lines[an_at + 1:])
        if len(qs) != len(ans):
            raise ValueError(f"{ch}-{no}: 問題{len(qs)}件に対し解答{len(ans)}件")
        sec = f"{ch}-{no}"
        dom = CH_DOM.get(ch) or CH1_DOM[sec]
        for n, q in enumerate(qs, 1):
            a = ans[n]
            if any(x >= len(q["c"]) for x in a["a"]):
                raise ValueError(f"{sec} 問{n}: 正解の記号が選択肢の範囲外")
            result.append({"id": f"b{ch}_{no}_{n}", "d": dom, "ch": ch, "sec": sec, "st": title,
                           "q": q["q"], "c": q["c"], "a": a["a"], "e": a["e"]})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(result)}問を {OUT} に書きました")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("使い方: python app_src/tools/parse_book.py <参考書PDFのパス>")
    main(Path(sys.argv[1]))
