# -*- coding: utf-8 -*-
"""仓库内只读事件校验器，由 GitHub Actions 在服务端执行（L3 attestation）。

只读校验 books/<书名>/events/*.json + 同仓 genre-map.json，输出结构化结果到 stdout，
由 workflow 写成 artifact。本脚本不写回仓库（受保护分支不需要 GITHUB_TOKEN 写权限）。

能力边界：event_sha1 是无密钥自洽哈希，只防误改/朴素篡改；能写仓库者可改字段后
重算哈希。genre-map.json 与事件同处公开仓库，能写仓库者可同时改指纹注册值与事件，
本脚本无法独立裁决真伪。它证明的是「仓库内事件自洽 + 提交历史」，不证明事件由本机
闸生成，也不证明文风或本地动笔时刻。外部信任根由 GitHub 提交历史/分支保护提供，
不由本脚本提供。

校验项（可断言）：
1. genre-map 题材→指纹 sha1 单射、schema 正确
2. 每章 prepare/seal 事件齐全，逐条重算 event_sha1（不信字段自报）
3. 事件引用的指纹 sha1 == 该题材注册值（服务端用 genre-map 裁决，不信事件自报）
4. prepare 早于 seal（用客户端时间，仅参考信号；服务端时间单独记录，见 workflow）
5. 正文 sha1 / C1报告 sha1 / L2报告 sha1 存在且为 40 位 hex（原文不入公开仓库）
"""
import argparse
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


def canonical_item_sha1(item):
    """事件条目 sha1：去掉自报 event_sha1 后按稳定序列化重算。"""
    clone = dict(item)
    clone.pop("event_sha1", None)
    raw = json.dumps(clone, sort_keys=True, ensure_ascii=False,
                     separators=(",", ":")).encode("utf-8")
    return sha1_bytes(raw)


def is_hex40(value):
    return isinstance(value, str) and len(value) == 40 and all(c in "0123456789abcdef" for c in value)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=ROOT, help="账本根目录（测试可指向临时目录）")
    args = ap.parse_args()
    root = os.path.abspath(args.root)
    gmap_path = os.path.join(root, "genre-map.json")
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
    for path in sorted(glob.glob(os.path.join(root, "books", "*", "events", "*.json"))):
        rel = os.path.relpath(path, root).replace("\\", "/")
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
            tag = "%s/%s" % (rel, item.get("kind"))
            if not item.get("event_sha1"):
                errs.append("%s 缺 event_sha1" % tag)
            elif canonical_item_sha1(item) != item.get("event_sha1"):
                errs.append("%s event_sha1 重算不符（自报不可信）" % tag)
            if not isinstance(item.get("client_time"), str):
                errs.append("%s 缺 client_time" % tag)
            if not is_hex40(item.get("fingerprint_sha1")):
                errs.append("%s fingerprint_sha1 非法" % tag)
            for field in ("binding_sha1", "body_sha1", "c1_report_sha1", "l2_report_sha1"):
                if field in item and not is_hex40(item[field]):
                    errs.append("%s %s 非法" % (tag, field))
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
