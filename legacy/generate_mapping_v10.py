#!/usr/bin/env python3
"""
Amazon → Walmart 类目映射表 v10 生成脚本
==========================================

设计原则：
  ✗ 移除 v3 作为类目映射源（v3 过时，类目映射准确率仅 ~44%）
  ✗ 移除"域内 BSR 推断"阶段（依赖 v3 L1，前提错）
  ✓ 保留 ASIN 真实数据匹配（唯一可信的数据驱动阶段）
  ✓ 非真实数据部分，全部走 LLM（Qwen-plus）
  ✓ v3 仅保留为「合规数据字典」（资质/认证/IP风险/合规说明）

三阶段:
  A. 真实数据匹配  — Walmart SKU × Amazon ASIN 交叉（~54% 覆盖）
  B. LLM 全量推理  — 剩余 PT 调用 Qwen，带候选 + KB 兜底（~46% 覆盖）
  C. 合规数据注入  — v3 合规列按 PT 名 left join

用法:
    export DASHSCOPE_API_KEY=sk-xxxxx
    python3 generate_mapping_v10.py \
        --wm      ~/Downloads/walmart_combined_stores.xlsx \
        --amz     ~/Downloads/亚马逊数据.csv \
        --v3      ~/Downloads/Amazon_to_Walmart_Category_Mapping_v3.xlsx \
        --output  ~/Downloads/Amazon_to_Walmart_Category_Mapping_v10.xlsx \
        --model   qwen-plus \
        --concurrency 100
"""

import os
import re
import json
import time
import asyncio
import argparse
import threading
from pathlib import Path
from collections import defaultdict

import pandas as pd
from openai import AsyncOpenAI
from tqdm import tqdm

# ═══════════════════════════════════════════════════════════════════
#  配置
# ═══════════════════════════════════════════════════════════════════

SCRIPT_DIR = Path(__file__).parent
PT_MAPPING_PATH = SCRIPT_DIR / "walmart_official_specs" / "PT_Mapping.xlsx"
CHECKPOINT_PATH = Path("/tmp/v10_llm_checkpoint.jsonl")
DASHSCOPE_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"

MODEL_PRICING = {
    "qwen-max":    (0.024, 0.096),
    "qwen-plus":   (0.0008, 0.002),
    "qwen-turbo":  (0.0003, 0.0006),
    "qwen-flash":  (0.00015, 0.0006),
}

# v3 常见 L1 → Amazon 实际数据里的 L1（保留用于候选集预过滤提示，非强制）
V3_TO_AMZ_L1_HINT = {
    "Beauty & Personal Care":       ["Health & Household"],
    "Baby":                          ["Baby Products"],
    "Camera & Photo":                ["Electronics"],
    "Garden & Outdoor":              ["Patio, Lawn & Garden"],
    "Electronics / Sports & Outdoors": ["Electronics", "Sports & Outdoors"],
}


# ═══════════════════════════════════════════════════════════════════
#  工具函数
# ═══════════════════════════════════════════════════════════════════

def parse_bsr(raw):
    if pd.isna(raw):
        return None
    m = re.findall(r"#[\d,]+\s+in\s*([^#$\n]+)", str(raw))
    return m[-1].strip().rstrip(".") if m else None


def get_seg(x, n):
    if pd.isna(x):
        return None
    parts = str(x).split(">")
    return parts[n].strip() if len(parts) > n else None


# ═══════════════════════════════════════════════════════════════════
#  数据加载
# ═══════════════════════════════════════════════════════════════════

def load_pt_hierarchy():
    """从 PT_Mapping.xlsx 读取 Walmart PT 完整层级"""
    df = pd.read_excel(PT_MAPPING_PATH, sheet_name="PT Mapping")
    hierarchy = {}
    for _, row in df.iterrows():
        pt = str(row.get("PT", "")).strip()
        if not pt:
            continue
        hierarchy[pt] = {
            "category": str(row.get("Category", "")).strip(),
            "ptg": str(row.get("PTG", "")).strip(),
        }
    print(f"✓ 加载 PT 层级: {len(hierarchy)} 个 PT")
    return hierarchy


def load_v3_compliance(v3_path):
    """仅从 v3 提取合规列 → {PT: compliance_dict}"""
    df = pd.read_excel(v3_path, sheet_name=0)
    comp = {}
    for _, row in df.iterrows():
        pt = str(row.get("Walmart Product Type", "")).strip()
        if not pt:
            continue
        comp[pt] = {
            "销售资质要求": str(row.get("销售资质要求", "")) if pd.notna(row.get("销售资质要求")) else "",
            "所需认证/文件": str(row.get("所需认证/文件", "")) if pd.notna(row.get("所需认证/文件")) else "",
            "IP侵权风险":   str(row.get("IP侵权风险", ""))   if pd.notna(row.get("IP侵权风险"))   else "",
            "合规说明":     str(row.get("合规说明", ""))     if pd.notna(row.get("合规说明"))     else "",
        }
    print(f"✓ 加载 v3 合规字典: {len(comp)} 条")
    return comp


def load_amazon_leaves(amz_path):
    """加载 Amazon 叶子类目信息"""
    print(f"✓ 加载 Amazon 数据: {amz_path}")
    amz = pd.read_csv(amz_path, encoding="utf-8-sig",
                      usecols=["类目路径树"], low_memory=False)

    leaf_info = {}
    for path_raw in amz["类目路径树"].dropna():
        path = str(path_raw).strip()
        parts = [p.strip() for p in path.split(">") if p.strip()]
        if not parts:
            continue
        leaf = parts[-1]
        l1 = parts[0] if len(parts) > 0 else ""
        l2 = parts[1] if len(parts) > 1 else ""
        l3 = parts[2] if len(parts) > 2 else l2
        if leaf not in leaf_info:
            leaf_info[leaf] = {"l1": l1, "l2": l2, "l3": l3, "path": path, "count": 0}
        leaf_info[leaf]["count"] += 1

    by_l1 = defaultdict(list)
    for leaf, info in leaf_info.items():
        by_l1[info["l1"]].append((leaf, info))
    for l1 in by_l1:
        by_l1[l1].sort(key=lambda x: -x[1]["count"])

    print(f"  Amazon 叶子: {len(leaf_info)} 个, L1 域: {len(by_l1)} 个")
    return leaf_info, dict(by_l1)


# ═══════════════════════════════════════════════════════════════════
#  阶段 A: 真实数据匹配
# ═══════════════════════════════════════════════════════════════════

def build_real_data_index(wm_path, amz_path):
    """Walmart × Amazon ASIN 交叉匹配，按 PT 聚合"""
    print("\n[阶段 A] 真实数据 ASIN 交叉匹配...")

    wm = pd.read_excel(wm_path, sheet_name="全部商品")
    asin_col = "asin" if "asin" in wm.columns else ("sku" if "sku" in wm.columns else "SKU(ASIN)")
    wm = wm[[asin_col, "productType"]].dropna()
    wm = wm.rename(columns={asin_col: "asin"})
    wm["asin"] = wm["asin"].astype(str).str.strip()
    wm = wm[wm["productType"] != "default"].drop_duplicates("asin")
    print(f"  Walmart 有效 ASIN: {len(wm):,}")

    amz = pd.read_csv(amz_path, encoding="utf-8-sig", low_memory=False)
    col_map = {
        "ASIN (商品ID)": "asin",
        "畅销排名":       "bsr_raw",
        "类目路径树":     "category_path",
    }
    amz = amz.rename(columns={k: v for k, v in col_map.items() if k in amz.columns})
    amz["asin"] = amz["asin"].astype(str).str.strip()
    amz["bsr_leaf"]  = amz["bsr_raw"].apply(parse_bsr)
    amz["path_leaf"] = amz["category_path"].apply(
        lambda x: str(x).split(">")[-1].strip() if pd.notna(x) else None
    )
    amz["path_l1"] = amz["category_path"].apply(lambda x: get_seg(x, 0))
    amz["path_l2"] = amz["category_path"].apply(lambda x: get_seg(x, 1))
    amz["path_l3"] = amz["category_path"].apply(
        lambda x: get_seg(x, 2) if pd.notna(x) and len(str(x).split(">")) > 2 else get_seg(x, 1)
    )
    print(f"  Amazon 总 ASIN: {len(amz):,}")

    merged = amz.merge(wm, on="asin", how="inner")
    print(f"  交叉匹配: {len(merged):,} 条, 覆盖 {merged['productType'].nunique()} 个 PT")

    pt_stats = {}
    for pt, grp in merged.groupby("productType"):
        n = len(grp)
        bsr_vc = grp["bsr_leaf"].dropna().value_counts()
        bsr_dist = [(c, int(v)) for c, v in bsr_vc.items()]

        l1_top = grp["path_l1"].dropna().value_counts().index[0] if grp["path_l1"].notna().any() else ""
        l2_top = grp["path_l2"].dropna().value_counts().index[0] if grp["path_l2"].notna().any() else ""
        l3_top = grp["path_l3"].dropna().value_counts().index[0] if grp["path_l3"].notna().any() else ""

        top_bsr = bsr_vc.index[0] if len(bsr_vc) > 0 else ""
        top_pct = float(bsr_vc.iloc[0] / n) if len(bsr_vc) > 0 else 0.0

        path_detail = " | ".join(
            f"{c}({cnt}条,{cnt/n:.0%})" for c, cnt in bsr_dist[:5]
        )

        if top_pct >= 0.8 and n >= 10:
            conf = "高"
        elif top_pct >= 0.6 and n >= 5:
            conf = "中"
        elif n >= 3:
            conf = "低"
        else:
            conf = "待验证"

        pt_stats[pt] = {
            "sample_count": n,
            "top_bsr": top_bsr,
            "top_pct": top_pct,
            "path_detail": path_detail,
            "amazon_l1": l1_top,
            "amazon_l2": l2_top,
            "amazon_l3": l3_top,
            "confidence": conf,
        }
    return pt_stats


# ═══════════════════════════════════════════════════════════════════
#  阶段 B: LLM 候选集构建
# ═══════════════════════════════════════════════════════════════════

def build_candidates(pt_name, category, ptg, by_l1, max_total=40):
    """
    候选集构建（不依赖 v3 L1）:
      1. 根据 PT 名 + Walmart Category 做关键词过滤
      2. 覆盖多个潜在 L1，不预设域
    """
    pt_lower = pt_name.lower()
    stop = {"the", "and", "for", "with", "other", "all", "set", "sets",
            "pack", "size", "type", "small", "large", "mini", "extra", "mens", "womens"}
    pt_words = set(re.findall(r"[a-z]{3,}", pt_lower)) - stop
    # 把 category/ptg 也加入关键词池
    for text in [category, ptg]:
        if text:
            pt_words |= set(re.findall(r"[a-z]{3,}", text.lower())) - stop

    def score_leaf(leaf, info):
        leaf_text = f"{leaf} {info['l1']} {info['l2']}".lower()
        leaf_words = set(re.findall(r"[a-z]{3,}", leaf_text)) - stop
        if not pt_words or not leaf_words:
            return 0
        overlap = pt_words & leaf_words
        if not overlap:
            return 0
        return len(overlap) / max(len(pt_words), len(leaf_words)) + 0.01 * len(overlap)

    # 全域打分排序
    scored = []
    for l1, leaves in by_l1.items():
        for leaf, info in leaves[:150]:  # 每个 L1 只看 top150，避免全量
            s = score_leaf(leaf, info)
            if s > 0:
                scored.append((s, leaf, info))

    scored.sort(reverse=True)
    seen = set()
    candidates = []
    for _, leaf, info in scored:
        if leaf not in seen:
            candidates.append((leaf, info))
            seen.add(leaf)
        if len(candidates) >= max_total:
            break

    return candidates


# ═══════════════════════════════════════════════════════════════════
#  阶段 B: LLM 调用
# ═══════════════════════════════════════════════════════════════════

SYSTEM_PROMPT = """你是 Walmart 与 Amazon 美国站类目体系专家。
为给定的 Walmart Product Type 找出最匹配的 Amazon 叶子类目。

答案来源:
  【候选】优先从我们提供的候选列表里选（有实际商品数据支撑）
  【KB】候选均不合适时，用你对 Amazon 官方类目体系的知识给出标准叶子路径

规则:
  1. 必须基于 Walmart 完整层级 (Category > PTG > PT) 判断语义
  2. 注意"歧义词陷阱":
     - Conditioners 在美容=护发素，在家电=空调
     - Pumps 在鞋类=高跟鞋，在工业类=泵
     - Cell 在电子=电池，在医疗=细胞
  3. 如果确实无合理映射（如纯服务类 Adult Care Services），返回 best_match=null
  4. confidence 标定:
     - 0.95+ : 候选中完美匹配 or KB 中有官方对应
     - 0.7-0.9 : 候选近似 or KB 高度相关
     - 0.5-0.7 : 有关联但不精确
     - <0.5 : 勉强相关，建议留空

严格输出 JSON，不要 markdown 代码块。"""


def build_user_prompt(pt, category, ptg, candidates):
    if candidates:
        cand_text = "\n".join(
            f'{i+1}. "{leaf}" — {info["path"]} (样本{info["count"]})'
            for i, (leaf, info) in enumerate(candidates)
        )
        cand_section = f"# 候选 Amazon 叶子（共 {len(candidates)} 个，来自采集数据）\n{cand_text}"
    else:
        cand_section = "# 候选 Amazon 叶子\n（无 — 采集数据未覆盖此品类，请用你的 Amazon 类目 KB 给出官方标准路径）"

    return f"""# Walmart Product Type
名称: {pt}
完整层级: {category} > {ptg} > {pt}

{cand_section}

# 输出 JSON
{{
  "best_match": "叶子名 或 null",
  "best_match_path": "完整 Amazon 路径，如 'Beauty & Personal Care > Hair Care > Shampoos'",
  "source": "候选 | KB | null",
  "confidence": 0.0-1.0,
  "reasoning": "中文简短理由，不超过50字",
  "second_choice": "备选或null"
}}"""


async def call_qwen_async(client, model, pt_info, candidates, sem, max_retries=3):
    user_prompt = build_user_prompt(
        pt_info["pt"], pt_info["category"], pt_info["ptg"], candidates
    )
    async with sem:
        for attempt in range(max_retries):
            try:
                resp = await client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": user_prompt},
                    ],
                    response_format={"type": "json_object"},
                    temperature=0.1,
                    max_tokens=300,
                )
                result = json.loads(resp.choices[0].message.content)
                return result, resp.usage.prompt_tokens, resp.usage.completion_tokens
            except json.JSONDecodeError as e:
                if attempt == max_retries - 1:
                    return {"best_match": None, "confidence": 0, "reasoning": f"JSON解析失败"}, 0, 0
                await asyncio.sleep(1)
            except Exception as e:
                err = str(e)
                if "rate" in err.lower() or "429" in err:
                    await asyncio.sleep(min(2 ** attempt, 10))
                    continue
                if attempt == max_retries - 1:
                    return {"best_match": None, "confidence": 0, "reasoning": f"API错误: {err[:50]}"}, 0, 0
                await asyncio.sleep(1)
    return None, 0, 0


# ═══════════════════════════════════════════════════════════════════
#  Checkpoint 线程安全
# ═══════════════════════════════════════════════════════════════════

_ckpt_lock = threading.Lock()


def load_checkpoint():
    results = {}
    if CHECKPOINT_PATH.exists():
        with open(CHECKPOINT_PATH, "r", encoding="utf-8") as f:
            for line in f:
                try:
                    obj = json.loads(line)
                    results[obj["pt"]] = obj
                except Exception:
                    pass
    return results


def save_checkpoint(record):
    with _ckpt_lock:
        with open(CHECKPOINT_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")


# ═══════════════════════════════════════════════════════════════════
#  阶段 B 执行
# ═══════════════════════════════════════════════════════════════════

async def run_llm_batch(todo_list, hierarchy, by_l1, leaf_info, args, api_key, done):
    """对 todo_list 中的 PT 并发调用 LLM"""
    client = AsyncOpenAI(
        api_key=api_key, base_url=DASHSCOPE_BASE_URL,
        timeout=60.0, max_retries=0,
    )
    sem = asyncio.Semaphore(args.concurrency)
    total_in = total_out = 0
    lock = asyncio.Lock()
    in_price, out_price = MODEL_PRICING[args.model]
    pbar = tqdm(total=len(todo_list), desc=f"LLM 并发={args.concurrency}")

    async def process_one(pt):
        nonlocal total_in, total_out
        if pt in done:
            pbar.update(1)
            return done[pt]

        h = hierarchy.get(pt, {"category": "", "ptg": ""})
        pt_info = {"pt": pt, "category": h["category"], "ptg": h["ptg"]}
        candidates = build_candidates(pt, h["category"], h["ptg"], by_l1, args.max_candidates)

        result, tok_in, tok_out = await call_qwen_async(
            client, args.model, pt_info, candidates, sem
        )
        async with lock:
            total_in += tok_in
            total_out += tok_out

        best = result.get("best_match") if result else None
        if best and not result.get("best_match_path"):
            info = leaf_info.get(best)
            if info:
                result["best_match_path"] = info["path"]

        record = {
            "pt": pt,
            "best_match": best,
            "best_match_path": result.get("best_match_path") if result else None,
            "source": result.get("source", "") if result else "",
            "confidence": result.get("confidence", 0) if result else 0,
            "reasoning": result.get("reasoning", "") if result else "",
            "second_choice": result.get("second_choice") if result else None,
            "has_candidates": len(candidates) > 0,
        }
        save_checkpoint(record)
        pbar.update(1)
        return record

    tasks = [process_one(pt) for pt in todo_list]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    pbar.close()
    await client.close()

    cost = (total_in * in_price + total_out * out_price) / 1000
    print(f"\n[阶段 B] LLM 用量: input={total_in:,}, output={total_out:,}, 费用=¥{cost:.3f}")

    return {r["pt"]: r for r in results if isinstance(r, dict)}, total_in, total_out, cost


# ═══════════════════════════════════════════════════════════════════
#  结果合并
# ═══════════════════════════════════════════════════════════════════

def build_final_df(hierarchy, pt_stats, llm_results, compliance):
    """合并所有阶段结果为最终 DataFrame"""
    rows = []
    # 用 hierarchy 的 PT 列表（来自 PT_Mapping.xlsx，权威版本）
    all_pts = set(hierarchy.keys()) | set(pt_stats.keys())
    counters = {"真实数据": 0, "LLM_候选": 0, "LLM_KB": 0, "无映射": 0}

    for pt in sorted(all_pts):
        h = hierarchy.get(pt, {"category": "", "ptg": ""})
        comp = compliance.get(pt, {})
        row = {
            "Walmart Category": h["category"],
            "Walmart PTG": h["ptg"],
            "Walmart Product Type": pt,
            "推荐Amazon L1": "",
            "推荐Amazon L2": "",
            "推荐Amazon L3": "",
            "推荐Amazon BSR类目": "",
            "推荐Amazon路径": "",
            "样本数": 0,
            "最高频BSR占比": "",
            "映射置信度": "无映射",
            "映射来源": "无映射",
            "LLM理由": "",
            "备选方案": "",
            "销售资质要求": comp.get("销售资质要求", ""),
            "所需认证/文件": comp.get("所需认证/文件", ""),
            "IP侵权风险": comp.get("IP侵权风险", ""),
            "合规说明": comp.get("合规说明", ""),
            "审核状态": "待审",
            "审核备注": "",
        }

        # 阶段 A: 真实数据
        if pt in pt_stats:
            s = pt_stats[pt]
            counters["真实数据"] += 1
            row.update({
                "推荐Amazon L1": s["amazon_l1"],
                "推荐Amazon L2": s["amazon_l2"],
                "推荐Amazon L3": s["amazon_l3"],
                "推荐Amazon BSR类目": s["top_bsr"],
                "推荐Amazon路径": s["path_detail"],
                "样本数": s["sample_count"],
                "最高频BSR占比": f'{s["top_pct"]:.1%}',
                "映射置信度": s["confidence"],
                "映射来源": "真实数据",
            })
        # 阶段 B: LLM
        elif pt in llm_results:
            r = llm_results[pt]
            conf = r.get("confidence", 0)
            best = r.get("best_match")
            path = r.get("best_match_path") or ""

            # 如果 LLM 只给了路径没给 leaf（KB 模式常见），从路径尾部提取
            if not best and path:
                parts = [p.strip() for p in path.split(">") if p.strip()]
                if parts:
                    best = parts[-1]

            if best and conf >= 0.5:
                source = r.get("source", "候选")
                if source == "候选":
                    counters["LLM_候选"] += 1
                    source_label = "LLM_候选"
                else:
                    counters["LLM_KB"] += 1
                    source_label = "LLM_KB"

                # 解析路径
                parts = [p.strip() for p in path.split(">") if p.strip()] if path else []
                row.update({
                    "推荐Amazon L1": parts[0] if len(parts) > 0 else "",
                    "推荐Amazon L2": parts[1] if len(parts) > 1 else "",
                    "推荐Amazon L3": parts[2] if len(parts) > 2 else (parts[1] if len(parts) > 1 else ""),
                    "推荐Amazon BSR类目": best,
                    "推荐Amazon路径": path,
                    "映射置信度": "LLM高" if conf >= 0.85 else ("LLM中" if conf >= 0.7 else "LLM低"),
                    "映射来源": source_label,
                    "LLM理由": r.get("reasoning", ""),
                    "备选方案": r.get("second_choice", "") or "",
                })
            else:
                counters["无映射"] += 1
                row["LLM理由"] = r.get("reasoning", "LLM 认为无合理映射")
        else:
            counters["无映射"] += 1

        rows.append(row)

    for k, v in counters.items():
        print(f"  {k}: {v}")

    return pd.DataFrame(rows)


# ═══════════════════════════════════════════════════════════════════
#  写出 Excel
# ═══════════════════════════════════════════════════════════════════

def write_excel(df, output_path, metadata):
    total = len(df)
    with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
        # Sheet 1: 完整映射表
        df.to_excel(writer, sheet_name="完整映射表", index=False)

        # Sheet 2: 汇总
        summary = [
            {"指标": "版本", "数值": "v10"},
            {"指标": "生成时间", "数值": metadata["ts"]},
            {"指标": "总 PT 数", "数值": total},
            {"指标": "真实数据", "数值": len(df[df["映射来源"] == "真实数据"])},
            {"指标": "LLM_候选", "数值": len(df[df["映射来源"] == "LLM_候选"])},
            {"指标": "LLM_KB", "数值": len(df[df["映射来源"] == "LLM_KB"])},
            {"指标": "无映射", "数值": len(df[df["映射来源"] == "无映射"])},
            {"指标": "", "数值": ""},
            {"指标": "LLM 模型", "数值": metadata["model"]},
            {"指标": "LLM 费用", "数值": f'¥{metadata["cost"]:.3f}'},
            {"指标": "", "数值": ""},
        ]
        for conf, cnt in df["映射置信度"].value_counts().items():
            summary.append({"指标": f"置信度 - {conf}", "数值": f"{cnt} ({cnt/total:.1%})"})
        pd.DataFrame(summary).to_excel(writer, sheet_name="汇总", index=False)

        # Sheet 3: 高中置信度速查
        quick = df[df["映射置信度"].isin(["高", "中", "LLM高", "LLM中"])].copy()
        quick = quick[["Walmart Category", "Walmart PTG", "Walmart Product Type",
                       "推荐Amazon BSR类目", "推荐Amazon路径", "映射置信度", "映射来源",
                       "销售资质要求", "所需认证/文件", "IP侵权风险"]]
        quick.to_excel(writer, sheet_name="高中置信度速查", index=False)

        # Sheet 4: LLM 推理明细
        llm_detail = df[df["映射来源"].str.startswith("LLM", na=False)].copy()
        llm_detail = llm_detail[["Walmart Product Type", "Walmart Category",
                                  "推荐Amazon BSR类目", "推荐Amazon路径",
                                  "映射置信度", "映射来源", "LLM理由", "备选方案"]]
        llm_detail.to_excel(writer, sheet_name="LLM推理明细", index=False)

        # Sheet 5: 按类目汇总
        cat_stats = []
        for cat, grp in df.groupby("Walmart Category"):
            if not cat:
                continue
            cat_stats.append({
                "Walmart Category": cat,
                "PT总数": len(grp),
                "真实数据": len(grp[grp["映射来源"] == "真实数据"]),
                "LLM增强": len(grp[grp["映射来源"].str.startswith("LLM", na=False)]),
                "无映射": len(grp[grp["映射来源"] == "无映射"]),
                "覆盖率": f'{(len(grp) - len(grp[grp["映射来源"] == "无映射"])) / len(grp):.1%}',
            })
        pd.DataFrame(cat_stats).sort_values("PT总数", ascending=False).to_excel(
            writer, sheet_name="按类目汇总", index=False
        )

    print(f"\n✓ v10 已保存: {output_path}")


# ═══════════════════════════════════════════════════════════════════
#  main
# ═══════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(description="v10 类目映射生成器（去 v3 化 + LLM 全量兜底）")
    parser.add_argument("--wm",   required=True)
    parser.add_argument("--amz",  required=True)
    parser.add_argument("--v3",   required=True, help="v3 Excel（仅用于合规列）")
    parser.add_argument("--output", required=True)
    parser.add_argument("--model", default="qwen-plus", choices=list(MODEL_PRICING.keys()))
    parser.add_argument("--concurrency", type=int, default=100)
    parser.add_argument("--max-candidates", type=int, default=40)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--reset", action="store_true")
    args = parser.parse_args()

    api_key = os.getenv("DASHSCOPE_API_KEY")
    if not api_key:
        print("错误: 请设置 DASHSCOPE_API_KEY 环境变量")
        return

    if args.reset and CHECKPOINT_PATH.exists():
        CHECKPOINT_PATH.unlink()
        print("已清除 checkpoint")

    print("=" * 65)
    print("   Amazon → Walmart 类目映射 v10 生成器")
    print("   (去 v3 化 · LLM 全量兜底 · 并发 {})".format(args.concurrency))
    print("=" * 65)

    # 加载所有数据源
    hierarchy = load_pt_hierarchy()
    compliance = load_v3_compliance(args.v3)
    leaf_info, by_l1 = load_amazon_leaves(args.amz)

    # 阶段 A
    pt_stats = build_real_data_index(args.wm, args.amz)

    # 阶段 B: 找出所有非真实数据的 PT
    all_pts = set(hierarchy.keys())
    todo_pts = sorted(all_pts - set(pt_stats.keys()))
    print(f"\n[阶段 B] 需要 LLM 处理: {len(todo_pts)} 个 PT")

    done = load_checkpoint() if args.resume else {}
    if done:
        print(f"  checkpoint 恢复: {len(done)} 条")

    llm_results, total_in, total_out, cost = asyncio.run(
        run_llm_batch(todo_pts, hierarchy, by_l1, leaf_info, args, api_key, done)
    )

    # 合并结果
    print(f"\n[阶段 C] 合并结果 + v3 合规注入...")
    df = build_final_df(hierarchy, pt_stats, llm_results, compliance)

    metadata = {
        "ts": time.strftime("%Y-%m-%d %H:%M"),
        "model": args.model,
        "cost": cost,
    }
    write_excel(df, args.output, metadata)

    # 摘要
    total = len(df)
    print(f"\n{'=' * 65}")
    print(f"           v10 生成完成")
    print(f"{'=' * 65}")
    print(f"  总 PT:          {total:,}")
    print(f"  真实数据:       {len(df[df['映射来源']=='真实数据']):,} ({len(df[df['映射来源']=='真实数据'])/total:.1%})")
    print(f"  LLM_候选:       {len(df[df['映射来源']=='LLM_候选']):,} ({len(df[df['映射来源']=='LLM_候选'])/total:.1%})")
    print(f"  LLM_KB:         {len(df[df['映射来源']=='LLM_KB']):,} ({len(df[df['映射来源']=='LLM_KB'])/total:.1%})")
    print(f"  无映射:         {len(df[df['映射来源']=='无映射']):,} ({len(df[df['映射来源']=='无映射'])/total:.1%})")
    print(f"  LLM 费用:       ¥{cost:.3f}")


if __name__ == "__main__":
    main()
