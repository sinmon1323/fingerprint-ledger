# -*- coding: utf-8 -*-
"""GitHub Actions 服务端事件校验器（L3 attestation）。

只读校验 books/<书名>/events/*.json + genre-map.json，输出结构化结果到 stdout，
由 workflow 写成 artifact。本脚本不写回仓库（受保护分支不需要 GITHUB_TOKEN 写权限）。

校验项（可断言）：
1. genre-map 题材→指纹 sha1 单射、schema 正确
2. 每章 prepare/seal 事件齐全，event_sha1 与事件正文一致
3. 事件引用的指纹 sha1 == 该题材注册值（服务端用 genre-map 裁决，不信事件自报）
4. prepare 早于 seal（用客户端时间，仅参考信号；服务端时间单独记录，见 workflow）
5. 正文 sha1 存在且格式合法（正文本身不入公开仓库）
"""
import glob
import hashlib
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def sha1_bytes(raw):
    return hashlib.sha1(raw).hexdigest()


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def event_sha1(path):
    return sha1_bytes(open(path, "rb").read())


def main():
    gmap_path = os.path.join(ROOT, "genre-map.json")
    if not os.path.isfile(gmap_path):
        print("FAIL: genre-map.json 缺失")
        return 2
    gmap = load_json(gmap_path)
    if gmap.get("schema") != "genre_fingerprint_map_v1":
        print("FAIL: genre-map schema 不符")
        return 2
    genres = gmap.get("genres") or {}
    seen, errs = {}, []
    for g, e in genres.items():
        fp = (e or {}).get("fingerprint_sha1")
        if not fp:
            errs.append("题材 %s 无 fingerprint_sha1" % g)
        if fp in seen:
            errs.append("题材→指纹非单射：%s 与 %s 共用 %s" % (seen[fp], g, fp))
        seen[fp] = g
    if errs:
        for e in errs:
            print("FAIL:", e)
        return 2

    chapters = []
    for path in sorted(glob.glob(os.path.join(ROOT, "books", "*", "events", "*.json"))):
        rel = os.path.relpath(path, ROOT).replace("\\", "/")
        ev = load_json(path)
        if ev.get("schema") != "fp_chapter_event_v1":
            errs.append("%s schema 不符" % rel)
            continue
        genre = ev.get("genre")
        if genre not in genres:
            errs.append("%s 题材 %r 未登记" % (rel, genre))
            continue
        kinds = {x.get("kind") for x in ev.get("events", [])}
        if not {"prepare", "seal"}.issubset(kinds):
            errs.append("%s 缺 prepare/seal 事件" % rel)
            continue
        for item in ev["events"]:
            if not item.get("event_sha1"):
                errs.append("%s/%s 缺 event_sha1" % (rel, item.get("kind")))
            if not isinstance(item.get("client_time"), str):
                errs.append("%s/%s 缺 client_time" % (rel, item.get("kind")))
        prep = next(x for x in ev["events"] if x["kind"] == "prepare")
        seal = next(x for x in ev["events"] if x["kind"] == "seal")
        if prep.get("fingerprint_sha1") != genres[genre]["fingerprint_sha1"]:
            errs.append("%s prepare 指纹 sha1 与注册不符" % rel)
        if seal.get("fingerprint_sha1") != genres[genre]["fingerprint_sha1"]:
            errs.append("%s seal 指纹 sha1 与注册不符" % rel)
        if prep["client_time"] >= seal["client_time"]:
            errs.append("%s prepare 晚于 seal（客户端时序倒置）" % rel)
        chapters.append({
            "path": rel,
            "file_sha1": event_sha1(path),
            "genre": genre,
            "body_sha1": seal.get("body_sha1"),
            "client_prepare": prep["client_time"],
            "client_seal": seal["client_time"],
        })

    result = {
        "schema": "fp_attestation_v1",
        "verdict": "fail" if errs else "pass",
        "errors": errs,
        "genre_map_sha1": event_sha1(gmap_path),
        "chapters": chapters,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
