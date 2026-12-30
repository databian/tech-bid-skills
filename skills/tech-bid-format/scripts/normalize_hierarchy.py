#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
技术标 Markdown 1–7 级标题层级规范化工具（幂等、秒级确定性后处理）。

核心规则：
1. 特殊 ### 块（如 工程特点 / 施工重点 / 施工难点）：
   - （n）标题 -> ####
   - n）特点描述/对策与建议 等子项 -> ##### + 正文
   - 下属 一、/二、/三、 等错级序号 -> ######（对应 6 级）+ 正文
2. 一般 ### 块下的 （n）短标题 -> ####；
   若某个 #### 下所有 n）子项均带冒号短标题（<=36字，且之前未出现 #####），统一升格为 ##### + 正文。
3. 修复 #### 下重复出现的 （n）编号碰撞：
   - 若同组 （n）均带冒号短标题（<=55字）或本身为短标题（<=50字），统一升格为 ##### + 正文，
     其下附带的 n）子项顺延为 ###### 或小写字母 a./b.；
   - 否则统一降为 n）正文行，消除同级编号重复。
"""

import argparse
import os
import re
import sys

H_RE = re.compile(r"^(#{1,7})\s+(.+)$")
PAREN_RE = re.compile(r"^（(\d+)）(.+)$")
HALF_RE = re.compile(r"^(\d+)）(.+)$")
CN_RE = re.compile(r"^([一二三四五六七八九十]+)、(.+)$")


def configure_stdio():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def split_colon(text, max_title_len=36):
    """若 text 前 max_title_len 字内存在中文冒号且之前无句号，拆为 (title, body)。"""
    idx = text.find("：")
    if idx <= 0 or idx > max_title_len:
        return None
    head = text[:idx].strip()
    if "。" in head:
        return None
    tail = text[idx + 1 :].strip()
    return head, tail


def split_cn_suggestion(inner):
    """将对策与建议下的错级‘一、...’拆分为（六级短标题, 正文）。"""
    sp = split_colon(inner, max_title_len=48)
    if sp:
        return sp
    for sep in ("，", "；"):
        sep_idx = inner.find(sep)
        if 4 <= sep_idx <= 28:
            return inner[:sep_idx].strip(), inner
    return inner[:20].strip(), inner


def process_special_h3_block(block_lines):
    """处理 工程特点 / 施工重点 / 施工难点 等特殊三级标题块。"""
    out = []
    for s in block_lines:
        if s.startswith("### "):
            out.append(s)
            continue

        pm = PAREN_RE.match(s)
        if pm:
            out.append("#### " + pm.group(2).strip())
            continue

        hm = HALF_RE.match(s)
        if hm:
            inner = hm.group(2).strip()
            sp = split_colon(inner, max_title_len=24)
            if sp:
                lbl, body = sp
                out.append("##### " + lbl)
                if body:
                    out.append(body)
            else:
                out.append("##### " + inner)
            continue

        cm = CN_RE.match(s)
        if cm:
            title, body = split_cn_suggestion(cm.group(2).strip())
            out.append("###### " + title)
            if body:
                out.append(body)
            continue

        out.append(s)
    return out


def promote_half_items_if_uniform(lines):
    """
    扫描每个 #### 段内的 1）2）... 子项：
    仅当该 #### 段内未出现 ##### 且全部 n）子项均为冒号短标题（<=36字）时，
    统一升格为 ##### + 正文，防止同段混编导致编号跳号。
    """
    result = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("#### "):
            result.append(line)
            i += 1
            seg = []
            while i < len(lines) and not H_RE.match(lines[i]):
                seg.append(lines[i])
                i += 1
            has_h5 = any(l.startswith("##### ") for l in seg)
            half_lines = [l for l in seg if HALF_RE.match(l)]
            can_promote = (
                not has_h5
                and len(half_lines) > 0
                and all(
                    split_colon(HALF_RE.match(l).group(2).strip(), 36) is not None
                    for l in half_lines
                )
            )
            if can_promote:
                for sl in seg:
                    hm = HALF_RE.match(sl)
                    if hm:
                        title, body = split_colon(hm.group(2).strip(), 36)
                        result.append("##### " + title)
                        if body:
                            result.append(body)
                    else:
                        result.append(sl)
            else:
                result.extend(seg)
        else:
            result.append(line)
            i += 1
    return result


def parse_paren_h5(line):
    inner = PAREN_RE.match(line).group(2).strip()
    sp = split_colon(inner, max_title_len=55)
    if sp:
        return sp
    if "。" not in inner and len(inner) <= 50:
        return inner, ""
    return None


def count_effective_cjk(lines):
    text = "".join(lines)
    return len(re.findall(r"[\u4e00-\u9fff]", text))


def normalize_lines(raw_lines, special_h3_names, max_h4_len):
    out = []
    i = 0
    n = len(raw_lines)
    cur_h_lvl = 0
    while i < n:
        s = raw_lines[i]
        hm = H_RE.match(s)
        if hm:
            cur_h_lvl = len(hm.group(1))

        # 1. 特殊 ### 块（工程特点 / 施工重点 / 施工难点）
        if hm and len(hm.group(1)) == 3 and hm.group(2).strip() in special_h3_names:
            blk = [s]
            i += 1
            while i < n:
                nh = H_RE.match(raw_lines[i])
                if nh and len(nh.group(1)) <= 3:
                    break
                blk.append(raw_lines[i])
                i += 1
            out.extend(process_special_h3_block(blk))
            continue

        # 2. 原有 #### 块（消解内部 （n） 碰撞）
        if hm and len(hm.group(1)) == 4:
            out.append(s)
            i += 1
            seg = []
            while i < n:
                nh = H_RE.match(raw_lines[i])
                if nh and len(nh.group(1)) <= 4:
                    break
                seg.append(raw_lines[i])
                i += 1

            paren_items = [l for l in seg if PAREN_RE.match(l)]
            if paren_items:
                all_h5_ok = all(parse_paren_h5(l) is not None for l in paren_items)
                if all_h5_ok:
                    in_new_h5 = False
                    for sl in seg:
                        pm = PAREN_RE.match(sl)
                        if pm:
                            title, body = parse_paren_h5(sl)
                            out.append("##### " + title)
                            in_new_h5 = True
                            if body:
                                out.append(body)
                            continue
                        hm_sub = HALF_RE.match(sl)
                        if hm_sub and in_new_h5:
                            inner_sub = hm_sub.group(2).strip()
                            sp6 = split_colon(inner_sub, max_title_len=45)
                            if sp6:
                                t6, b6 = sp6
                                out.append("###### " + t6)
                                if b6:
                                    out.append(b6)
                            else:
                                idx_num = int(hm_sub.group(1))
                                letter = chr(ord("a") + (idx_num - 1) % 26)
                                out.append(f"{letter}.{inner_sub}")
                            continue
                        out.append(sl)
                else:
                    for sl in seg:
                        pm = PAREN_RE.match(sl)
                        if pm:
                            out.append(f"{pm.group(1)}）{pm.group(2).strip()}")
                        else:
                            out.append(sl)
            else:
                out.extend(seg)
            continue

        # 3. 仅当处于 ### (cur_h_lvl == 3) 下的 （n） 短标题 -> 升格 ####，避免误伤 H1/H2 下的合法列表
        pm = PAREN_RE.match(s)
        if pm and cur_h_lvl == 3:
            inner = pm.group(2).strip()
            if "。" not in inner and len(inner) <= max_h4_len:
                out.append("#### " + inner)
                i += 1
                continue
            sp = split_colon(inner, max_title_len=45)
            if sp:
                out.append("#### " + sp[0])
                if sp[1]:
                    out.append(sp[1])
                i += 1
                continue

        out.append(s)
        i += 1

    return promote_half_items_if_uniform(out)


def normalize_file(fpath, special_h3_names, max_h4_len, dry_run=False):
    with open(fpath, "r", encoding="utf-8-sig") as f:
        raw_lines = [l.strip() for l in f if l.strip()]

    final_lines = normalize_lines(raw_lines, special_h3_names, max_h4_len)

    cjk_before = count_effective_cjk(raw_lines)
    cjk_after = count_effective_cjk(final_lines)
    if cjk_before > 0 and cjk_after < int(cjk_before * 0.92):
        raise RuntimeError(
            f"异常内容丢失保护触发：{fpath} 规范化前汉字 {cjk_before}，后 {cjk_after}"
        )

    changed = final_lines != raw_lines
    if changed and not dry_run:
        with open(fpath, "w", encoding="utf-8") as f:
            f.write("\n".join(final_lines) + "\n")

    counts = {lvl: 0 for lvl in range(1, 8)}
    for l in final_lines:
        m = H_RE.match(l)
        if m:
            counts[len(m.group(1))] += 1
    return changed, counts


def collect_target_files(input_path):
    if os.path.isfile(input_path):
        return [input_path]
    if os.path.isdir(input_path):
        return [
            os.path.join(input_path, f)
            for f in sorted(os.listdir(input_path))
            if f.endswith(".md") and not f.startswith("_")
        ]
    raise FileNotFoundError(f"输入路径不存在：{input_path}")


def main():
    configure_stdio()
    parser = argparse.ArgumentParser(
        description="技术标 Markdown 章节 1–7 级标题层级幂等规范化工具。"
    )
    parser.add_argument("input_path", help="章节目录（如 05_chapters）或单个 .md 文件路径")
    parser.add_argument(
        "--dry-run", action="store_true", help="仅检查与统计改动情况，不写入磁盘"
    )
    parser.add_argument(
        "--special-h3",
        default="工程特点,施工重点,施工难点",
        help="需严格套用 4/5/6 级样式的特殊 ### 标题名（逗号分隔）",
    )
    parser.add_argument(
        "--max-h4-len",
        type=int,
        default=65,
        help="### 下无冒号（n）短标题升格为 #### 的最大字符长度（默认 65）",
    )
    args = parser.parse_args()

    special_h3 = {s.strip() for s in args.special_h3.split(",") if s.strip()}
    files = collect_target_files(args.input_path)
    if not files:
        raise RuntimeError(f"未找到可处理的 .md 文件：{args.input_path}")

    totals = {lvl: 0 for lvl in range(1, 8)}
    changed_files = 0
    for fpath in files:
        changed, counts = normalize_file(
            fpath, special_h3, args.max_h4_len, dry_run=args.dry_run
        )
        if changed:
            changed_files += 1
        for k, v in counts.items():
            totals[k] += v
        flag = "[CHANGED]" if changed else "[UNCHANGED]"
        print(
            f"{flag} {os.path.basename(fpath)}: "
            + " ".join(f"H{lvl}={counts[lvl]}" for lvl in range(1, 8) if counts[lvl] or lvl <= 6)
        )

    mode_tag = "DRY-RUN" if args.dry_run else "APPLIED"
    print(f"SUMMARY ({mode_tag}): files={len(files)}, changed={changed_files}, totals={totals}")


if __name__ == "__main__":
    main()
