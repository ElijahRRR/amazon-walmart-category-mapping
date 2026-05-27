#!/usr/bin/env python3
"""
Amazon → Walmart 类目映射表 v11
================================

v10 的问题：真实数据只看 BSR 频率，最高频不一定对
v11 的改进：把真实商品标题 + BSR 分布一起喂给 LLM，让它做语义验证

输入:
  - Walmart 合并数据 (ASIN × productType)
  - Amazon 采集数据 (ASIN × 标题 × BSR × 类目路径)
  - v3 (仅合规字段)
  - PT_Mapping.xlsx (PT 层级)

三阶段:
  A. ASIN 交叉匹配 → 得到"每个 PT 下的真实商品 + Amazon 类目分布"
  B. LLM 语义验证:
     - 有真实数据的 PT: 喂商品标题 + BSR 分布，LLM 决定正确叶子
     - 无真实数据的 PT: LLM_KB 纯推理
  C. 合规数据注入

用法:
    export DASHSCOPE_API_KEY=sk-xxxxx
    python3 generate_mapping_v11.py \
        --wm      ~/Downloads/walmart_combined_stores.xlsx \
        --amz     ~/Downloads/亚马逊数据.csv \
        --v3      ~/Downloads/Amazon_to_Walmart_Category_Mapping_v3.xlsx \
        --output  ~/Downloads/Amazon_to_Walmart_Category_Mapping_v11.xlsx \
        --concurrency 100
"""

import os
import re
import json
import time
import asyncio
import argparse
import threading
import random
from pathlib import Path
from collections import defaultdict, Counter

import pandas as pd
from openai import AsyncOpenAI
from tqdm import tqdm

SCRIPT_DIR = Path(__file__).parent
PT_MAPPING_PATH = SCRIPT_DIR / "walmart_official_specs" / "PT_Mapping.xlsx"
CKPT_PATH = Path("/tmp/v11_llm_checkpoint.jsonl")
DASHSCOPE_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"

MODEL_PRICING = {
    "qwen-max":    (0.024, 0.096),
    "qwen-plus":   (0.0008, 0.002),
    "qwen-turbo":  (0.0003, 0.0006),
    "qwen-flash":  (0.00015, 0.0006),
}

# 每个 PT 给 LLM 看多少个商品标题
SAMPLE_PRODUCTS_PER_PT = 10
# BSR 分布只保留前 N 个叶子
BSR_TOP_N = 5

_ckpt_lock = threading.Lock()


# ═══════════════════════════════════════════════════════════════════
#  工具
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


def save_ckpt(r):
    with _ckpt_lock:
        with open(CKPT_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def load_ckpt():
    done = {}
    if CKPT_PATH.exists():
        with open(CKPT_PATH) as f:
            for line in f:
                try:
                    o = json.loads(line)
                    done[o["pt"]] = o
                except Exception:
                    pass
    return done


# ═══════════════════════════════════════════════════════════════════
#  数据加载
# ═══════════════════════════════════════════════════════════════════

def load_pt_hierarchy():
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
    print(f"✓ 加载 PT 层级: {len(hierarchy)} 个")
    return hierarchy


def load_v3_compliance(v3_path):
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
    print(f"✓ 加载 v3 合规: {len(comp)} 条")
    return comp


# ═══════════════════════════════════════════════════════════════════
#  阶段 A: 交叉匹配 + 样本聚合
# ═══════════════════════════════════════════════════════════════════

def build_pt_samples(wm_path, amz_path):
    """
    对每个 PT 聚合:
      - BSR 叶子分布 (Counter)
      - 商品标题样本 (list of str)
      - Amazon 路径分布
    """
    print("\n[阶段 A] 交叉匹配 + 样本聚合...")

    wm = pd.read_excel(wm_path, sheet_name="全部商品")
    asin_col = "asin" if "asin" in wm.columns else ("sku" if "sku" in wm.columns else "SKU(ASIN)")
    wm = wm[[asin_col, "productType"]].dropna()
    wm = wm.rename(columns={asin_col: "asin"})
    wm["asin"] = wm["asin"].astype(str).str.strip()
    wm = wm[wm["productType"] != "default"].drop_duplicates("asin")
    print(f"  Walmart ASIN: {len(wm):,}")

    amz = pd.read_csv(amz_path, encoding="utf-8-sig", low_memory=False)
    col_map = {
        "ASIN (商品ID)": "asin",
        "畅销排名": "bsr_raw",
        "类目路径树": "category_path",
        "商品标题": "title",
    }
    amz = amz.rename(columns={k: v for k, v in col_map.items() if k in amz.columns})
    amz["asin"] = amz["asin"].astype(str).str.strip()
    amz["bsr_leaf"] = amz["bsr_raw"].apply(parse_bsr)
    amz["path_leaf"] = amz["category_path"].apply(
        lambda x: str(x).split(">")[-1].strip() if pd.notna(x) else None
    )
    amz["path_l1"] = amz["category_path"].apply(lambda x: get_seg(x, 0))
    amz["path_l2"] = amz["category_path"].apply(lambda x: get_seg(x, 1))
    amz["path_l3"] = amz["category_path"].apply(
        lambda x: get_seg(x, 2) if pd.notna(x) and len(str(x).split(">")) > 2 else get_seg(x, 1)
    )
    print(f"  Amazon ASIN: {len(amz):,}")

    merged = amz.merge(wm, on="asin", how="inner")
    print(f"  交叉匹配: {len(merged):,} 条, 覆盖 {merged['productType'].nunique()} 个 PT")

    pt_samples = {}
    for pt, grp in merged.groupby("productType"):
        # BSR 叶子分布（带完整路径）
        bsr_with_path = []
        for _, r in grp.iterrows():
            if pd.notna(r["bsr_leaf"]) and pd.notna(r["category_path"]):
                bsr_with_path.append((r["bsr_leaf"], r["category_path"]))

        leaf_counter = Counter(l for l, _ in bsr_with_path)
        leaf_to_path = {}
        for leaf, path in bsr_with_path:
            if leaf not in leaf_to_path:
                leaf_to_path[leaf] = path

        # 路径叶子分布（备用）
        path_leaf_counter = Counter(grp["path_leaf"].dropna())

        # 采样商品标题（多样化：top 3 BSR 每个采样 3-4 个）
        titles = []
        top_bsrs = [b for b, _ in leaf_counter.most_common(3)]
        for bsr in top_bsrs:
            sub = grp[grp["bsr_leaf"] == bsr]
            sub_titles = sub["title"].dropna().head(4).tolist()
            titles.extend(sub_titles)
        # 补充：如果不够 10 个，从全部里再取
        if len(titles) < SAMPLE_PRODUCTS_PER_PT:
            more = grp["title"].dropna().tolist()
            random.seed(hash(pt) % (2 ** 32))
            random.shuffle(more)
            for t in more:
                if t not in titles:
                    titles.append(t)
                if len(titles) >= SAMPLE_PRODUCTS_PER_PT:
                    break
        titles = titles[:SAMPLE_PRODUCTS_PER_PT]

        # 截断过长标题
        titles = [t[:150] if isinstance(t, str) else "" for t in titles]

        # Amazon L1/L2/L3 最高频
        l1_top = grp["path_l1"].dropna().value_counts()
        l2_top = grp["path_l2"].dropna().value_counts()
        l3_top = grp["path_l3"].dropna().value_counts()

        pt_samples[pt] = {
            "n": len(grp),
            "leaf_counter": leaf_counter,
            "leaf_to_path": leaf_to_path,
            "path_leaf_counter": path_leaf_counter,
            "sample_titles": titles,
            "amazon_l1": l1_top.index[0] if len(l1_top) > 0 else "",
            "amazon_l2": l2_top.index[0] if len(l2_top) > 0 else "",
            "amazon_l3": l3_top.index[0] if len(l3_top) > 0 else "",
        }

    return pt_samples, merged


def build_amazon_leaf_index(merged_or_amz):
    """构建 Amazon 叶子类目索引（给无真实数据的 PT 作候选集用）"""
    if isinstance(merged_or_amz, pd.DataFrame):
        df = merged_or_amz
    else:
        df = merged_or_amz

    leaf_info = {}
    by_l1 = defaultdict(list)
    for _, r in df.dropna(subset=["path_leaf"]).iterrows():
        leaf = r["path_leaf"]
        if leaf not in leaf_info:
            leaf_info[leaf] = {
                "l1": r.get("path_l1") or "",
                "l2": r.get("path_l2") or "",
                "l3": r.get("path_l3") or "",
                "path": r.get("category_path") or "",
                "count": 0,
            }
        leaf_info[leaf]["count"] += 1

    for leaf, info in leaf_info.items():
        by_l1[info["l1"]].append((leaf, info))
    for l1 in by_l1:
        by_l1[l1].sort(key=lambda x: -x[1]["count"])

    return leaf_info, dict(by_l1)


# ═══════════════════════════════════════════════════════════════════
#  阶段 B: LLM Prompts
# ═══════════════════════════════════════════════════════════════════

# Prompt 1: 有真实数据的 PT - 语义验证
SYSTEM_VERIFY = """你是 Walmart 与 Amazon 美国站类目专家。
给你一个 Walmart Product Type 的真实商品数据 + Amazon 类目频率分布，
请基于商品的**实际语义**判断：哪个 Amazon 叶子类目才是**正确**的归属。

关键规则：
  1. 频率高不一定对！卖家可能错分类目，导致最高频的其实是误分
  2. 看商品标题的实际内容（品牌、用途、材质），而非卖家填的类目
  3. 如果最高频就是对的，直接确认即可
  4. 如果需要纠正，必须基于商品标题证据说明理由
  5. 如果发现该 PT 下实际混了多类商品，在 reasoning 里指出

输出字段:
  - verified_leaf: 最终判定的正确叶子类目名
  - verified_path: 完整 Amazon 路径
  - verdict: "confirm_top" (确认最高频) | "correct_to_other" (纠正为其他) | "correct_to_kb" (用 Amazon KB 中更准的路径)
  - confidence: 0.0-1.0
  - reasoning: 50字内中文理由

严格输出 JSON。"""


def build_verify_prompt(pt, category, ptg, samples):
    n = samples["n"]
    titles = samples["sample_titles"]
    leaf_counter = samples["leaf_counter"]
    leaf_to_path = samples["leaf_to_path"]

    titles_text = "\n".join(f"  {i+1}. {t}" for i, t in enumerate(titles))

    bsr_lines = []
    for leaf, cnt in leaf_counter.most_common(BSR_TOP_N):
        pct = cnt / sum(leaf_counter.values()) if sum(leaf_counter.values()) > 0 else 0
        path = leaf_to_path.get(leaf, "")
        bsr_lines.append(f"  • {leaf} ({pct:.0%}, {cnt}条) — 路径: {path}")
    bsr_text = "\n".join(bsr_lines) if bsr_lines else "  (无 BSR 数据)"

    return f"""# Walmart Product Type
名称: {pt}
层级: {category} > {ptg} > {pt}
该 PT 下真实匹配商品数: {n}

# 实际商品标题样本（来自 Walmart 在售）
{titles_text}

# 这些商品在 Amazon 的 BSR 类目分布（卖家填报可能有误）
{bsr_text}

# 任务
看标题实际语义 + 分布，判定正确的 Amazon 叶子。
- 如果最高频正确 → verdict=confirm_top
- 如果应该是分布里的第 2/3 位 → verdict=correct_to_other
- 如果这些都不对，Amazon 体系里有更合适的 → verdict=correct_to_kb

# JSON 输出
{{
  "verified_leaf": "...",
  "verified_path": "完整 Amazon 路径",
  "verdict": "confirm_top | correct_to_other | correct_to_kb",
  "confidence": 0.0-1.0,
  "reasoning": "50字理由"
}}"""


# Prompt 2: 无真实数据的 PT - 纯 KB 推理
SYSTEM_KB = """你是 Walmart 与 Amazon 美国站类目专家。
给你一个 Walmart Product Type 和完整层级，基于你的 Amazon 类目知识给出标准叶子路径。

规则:
  1. 必须给 Amazon 官方存在的路径，不编造
  2. 看 Walmart 层级消歧义 (Conditioners 美容=护发 / 家电=空调)
  3. 禁售/受限类目明确标记 (restricted=true)
  4. Amazon 确实无对应，标 (no_amazon_equivalent=true)

严格 JSON 输出。"""


def build_kb_prompt(pt, category, ptg):
    return f"""# Walmart Product Type
名称: {pt}
层级: {category} > {ptg} > {pt}

请基于 Amazon 官方类目体系给出最匹配的叶子路径。

# JSON 输出
{{
  "best_match_path": "完整路径",
  "best_match": "叶子名",
  "confidence": 0.0-1.0,
  "reasoning": "50字",
  "restricted": true/false,
  "no_amazon_equivalent": true/false
}}"""


# ═══════════════════════════════════════════════════════════════════
#  LLM 调用
# ═══════════════════════════════════════════════════════════════════

async def call_llm(client, model, system_prompt, user_prompt, sem, retries=3):
    async with sem:
        for attempt in range(retries):
            try:
                resp = await client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    response_format={"type": "json_object"},
                    temperature=0.1,
                    max_tokens=400,
                )
                return json.loads(resp.choices[0].message.content), resp.usage.prompt_tokens, resp.usage.completion_tokens
            except json.JSONDecodeError:
                if attempt == retries - 1:
                    return None, 0, 0
                await asyncio.sleep(1)
            except Exception as e:
                err = str(e)
                if "rate" in err.lower() or "429" in err:
                    await asyncio.sleep(min(2 ** attempt, 10))
                    continue
                if attempt == retries - 1:
                    return None, 0, 0
                await asyncio.sleep(1)
    return None, 0, 0


# ═══════════════════════════════════════════════════════════════════
#  并发执行
# ═══════════════════════════════════════════════════════════════════

async def run_batch(all_pts, hierarchy, pt_samples, args, api_key, done):
    """
    对所有 PT 并发调用 LLM:
      - 有真实数据 → verify prompt
      - 无真实数据 → kb prompt
    """
    client = AsyncOpenAI(
        api_key=api_key, base_url=DASHSCOPE_BASE_URL,
        timeout=120.0, max_retries=0,
    )
    sem = asyncio.Semaphore(args.concurrency)
    total_in = total_out = 0
    lock = asyncio.Lock()
    pbar = tqdm(total=len(all_pts), desc=f"LLM 并发={args.concurrency}")

    async def process_one(pt):
        nonlocal total_in, total_out
        if pt in done:
            pbar.update(1)
            return done[pt]

        h = hierarchy.get(pt, {"category": "", "ptg": ""})

        if pt in pt_samples:
            # 有真实数据 → 语义验证
            user_prompt = build_verify_prompt(pt, h["category"], h["ptg"], pt_samples[pt])
            result, t_in, t_out = await call_llm(
                client, args.model, SYSTEM_VERIFY, user_prompt, sem
            )
            mode = "verify"
        else:
            # 无真实数据 → KB 推理
            user_prompt = build_kb_prompt(pt, h["category"], h["ptg"])
            result, t_in, t_out = await call_llm(
                client, args.model, SYSTEM_KB, user_prompt, sem
            )
            mode = "kb"

        async with lock:
            total_in += t_in
            total_out += t_out

        record = {"pt": pt, "mode": mode}
        if result:
            record.update(result)
        save_ckpt(record)
        pbar.update(1)
        return record

    tasks = [process_one(pt) for pt in all_pts]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    pbar.close()
    await client.close()

    in_price, out_price = MODEL_PRICING[args.model]
    cost = (total_in * in_price + total_out * out_price) / 1000
    print(f"\n  Token: in={total_in:,}, out={total_out:,} | 费用=¥{cost:.3f}")

    return {r["pt"]: r for r in results if isinstance(r, dict)}, total_in, total_out, cost


# ═══════════════════════════════════════════════════════════════════
#  合并结果
# ═══════════════════════════════════════════════════════════════════

def build_final_df(hierarchy, pt_samples, llm_results, compliance):
    rows = []
    all_pts = set(hierarchy.keys()) | set(pt_samples.keys())
    counters = {
        "真实验证_确认": 0, "真实验证_纠正": 0, "真实验证_KB替换": 0,
        "LLM_KB": 0, "受限": 0, "Amazon无对应": 0, "无映射": 0
    }

    for pt in sorted(all_pts):
        h = hierarchy.get(pt, {"category": "", "ptg": ""})
        comp = compliance.get(pt, {})
        s = pt_samples.get(pt, {})
        r = llm_results.get(pt, {})

        row = {
            "Walmart Category": h["category"],
            "Walmart PTG": h["ptg"],
            "Walmart Product Type": pt,
            "推荐Amazon L1": "",
            "推荐Amazon L2": "",
            "推荐Amazon L3": "",
            "推荐Amazon BSR类目": "",
            "推荐Amazon路径": "",
            "ASIN样本数": s.get("n", 0),
            "BSR分布": "",
            "映射置信度": "无映射",
            "映射来源": "无映射",
            "LLM判定": "",
            "LLM理由": "",
            "销售资质要求": comp.get("销售资质要求", ""),
            "所需认证/文件": comp.get("所需认证/文件", ""),
            "IP侵权风险": comp.get("IP侵权风险", ""),
            "合规说明": comp.get("合规说明", ""),
            "审核状态": "待审",
            "审核备注": "",
        }

        if pt in pt_samples:
            # 有真实数据
            leaf_counter = s["leaf_counter"]
            top_leaf, top_count = leaf_counter.most_common(1)[0] if leaf_counter else ("", 0)
            total = sum(leaf_counter.values())
            top_pct = top_count / total if total > 0 else 0

            # BSR 分布字符串（给审核人看）
            bsr_dist = " | ".join(
                f"{leaf}({cnt}条,{cnt/total:.0%})"
                for leaf, cnt in leaf_counter.most_common(5)
            )
            row["BSR分布"] = bsr_dist

            verdict = r.get("verdict", "")
            llm_leaf = r.get("verified_leaf") or ""
            llm_path = r.get("verified_path") or ""
            conf = r.get("confidence", 0)

            if verdict == "confirm_top" and conf >= 0.5:
                # 最高频被 LLM 确认
                counters["真实验证_确认"] += 1
                parts = [p.strip() for p in llm_path.split(">") if p.strip()] if llm_path else []
                row.update({
                    "推荐Amazon L1": parts[0] if len(parts) > 0 else s.get("amazon_l1", ""),
                    "推荐Amazon L2": parts[1] if len(parts) > 1 else s.get("amazon_l2", ""),
                    "推荐Amazon L3": parts[2] if len(parts) > 2 else s.get("amazon_l3", ""),
                    "推荐Amazon BSR类目": llm_leaf or top_leaf,
                    "推荐Amazon路径": llm_path or s["leaf_to_path"].get(top_leaf, ""),
                    "映射置信度": "真实_高" if (top_pct >= 0.8 and s["n"] >= 10) else "真实_中" if top_pct >= 0.6 else "真实_低",
                    "映射来源": "真实_LLM确认",
                    "LLM判定": "确认最高频正确",
                    "LLM理由": r.get("reasoning", ""),
                })
            elif verdict == "correct_to_other" and llm_leaf and conf >= 0.5:
                # LLM 纠正到分布里的其他叶子
                counters["真实验证_纠正"] += 1
                parts = [p.strip() for p in llm_path.split(">") if p.strip()] if llm_path else []
                row.update({
                    "推荐Amazon L1": parts[0] if len(parts) > 0 else "",
                    "推荐Amazon L2": parts[1] if len(parts) > 1 else "",
                    "推荐Amazon L3": parts[2] if len(parts) > 2 else "",
                    "推荐Amazon BSR类目": llm_leaf,
                    "推荐Amazon路径": llm_path,
                    "映射置信度": "真实_纠正",
                    "映射来源": "真实_LLM纠正",
                    "LLM判定": f"纠正：最高频'{top_leaf}'→'{llm_leaf}'",
                    "LLM理由": r.get("reasoning", ""),
                })
            elif verdict == "correct_to_kb" and llm_path and conf >= 0.5:
                # LLM 用 KB 里的路径覆盖
                counters["真实验证_KB替换"] += 1
                parts = [p.strip() for p in llm_path.split(">") if p.strip()]
                row.update({
                    "推荐Amazon L1": parts[0] if len(parts) > 0 else "",
                    "推荐Amazon L2": parts[1] if len(parts) > 1 else "",
                    "推荐Amazon L3": parts[2] if len(parts) > 2 else "",
                    "推荐Amazon BSR类目": llm_leaf or (parts[-1] if parts else ""),
                    "推荐Amazon路径": llm_path,
                    "映射置信度": "真实_KB替换",
                    "映射来源": "真实_KB覆盖",
                    "LLM判定": f"BSR分布全不对，用Amazon KB: {llm_leaf}",
                    "LLM理由": r.get("reasoning", ""),
                })
            else:
                # LLM 没响应或低置信，用频率结果兜底
                counters["真实验证_确认"] += 1
                top_path = s["leaf_to_path"].get(top_leaf, "")
                parts = [p.strip() for p in top_path.split(">") if p.strip()] if top_path else []
                row.update({
                    "推荐Amazon L1": s.get("amazon_l1", ""),
                    "推荐Amazon L2": s.get("amazon_l2", ""),
                    "推荐Amazon L3": s.get("amazon_l3", ""),
                    "推荐Amazon BSR类目": top_leaf,
                    "推荐Amazon路径": top_path,
                    "映射置信度": "真实_高" if (top_pct >= 0.8 and s["n"] >= 10) else "真实_中" if top_pct >= 0.6 else "真实_低",
                    "映射来源": "真实_频率兜底",
                    "LLM判定": "LLM无响应,使用频率结果",
                })
        else:
            # 无真实数据 → 看 LLM_KB 响应
            if r.get("no_amazon_equivalent"):
                counters["Amazon无对应"] += 1
                row["映射来源"] = "Amazon无对应"
                row["映射置信度"] = "无对应"
                row["LLM理由"] = r.get("reasoning", "")
            elif r.get("restricted"):
                counters["受限"] += 1
                row["映射来源"] = "受限类目"
                row["映射置信度"] = "受限"
                row["LLM理由"] = r.get("reasoning", "")
                row["审核备注"] = "受限类目"
            elif r.get("best_match_path") and r.get("confidence", 0) >= 0.5:
                counters["LLM_KB"] += 1
                path = r["best_match_path"]
                parts = [p.strip() for p in path.split(">") if p.strip()]
                best = r.get("best_match") or (parts[-1] if parts else "")
                conf = r.get("confidence", 0)
                row.update({
                    "推荐Amazon L1": parts[0] if len(parts) > 0 else "",
                    "推荐Amazon L2": parts[1] if len(parts) > 1 else "",
                    "推荐Amazon L3": parts[2] if len(parts) > 2 else "",
                    "推荐Amazon BSR类目": best,
                    "推荐Amazon路径": path,
                    "映射置信度": "LLM_KB高" if conf >= 0.85 else "LLM_KB中",
                    "映射来源": "LLM_KB",
                    "LLM理由": r.get("reasoning", ""),
                })
            else:
                counters["无映射"] += 1
                row["LLM理由"] = r.get("reasoning", "")

        rows.append(row)

    print("\n  统计:")
    for k, v in counters.items():
        print(f"    {k}: {v}")

    return pd.DataFrame(rows)


# ═══════════════════════════════════════════════════════════════════
#  写 Excel
# ═══════════════════════════════════════════════════════════════════

def write_excel(df, output_path, metadata):
    total = len(df)
    with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="完整映射表", index=False)

        # 汇总
        summary = [
            {"指标": "版本", "数值": "v11 (真实商品 + LLM 语义验证)"},
            {"指标": "生成时间", "数值": metadata["ts"]},
            {"指标": "总 PT", "数值": total},
            {"指标": "", "数值": ""},
        ]
        for src, cnt in df["映射来源"].value_counts().items():
            summary.append({"指标": f"来源-{src}", "数值": f"{cnt} ({cnt/total:.1%})"})
        summary.append({"指标": "", "数值": ""})
        for conf, cnt in df["映射置信度"].value_counts().items():
            summary.append({"指标": f"置信度-{conf}", "数值": f"{cnt} ({cnt/total:.1%})"})
        summary.append({"指标": "", "数值": ""})
        summary.append({"指标": "LLM 模型", "数值": metadata["model"]})
        summary.append({"指标": "LLM 费用", "数值": f'¥{metadata["cost"]:.3f}'})
        pd.DataFrame(summary).to_excel(writer, sheet_name="汇总", index=False)

        # LLM 纠正明细
        corrected = df[df["映射来源"] == "真实_LLM纠正"].copy()
        if len(corrected) > 0:
            corrected[["Walmart Product Type", "Walmart Category", "BSR分布",
                        "推荐Amazon路径", "LLM判定", "LLM理由"]].to_excel(
                writer, sheet_name="LLM纠正明细", index=False)

        # KB 替换明细
        kb_replaced = df[df["映射来源"] == "真实_KB覆盖"].copy()
        if len(kb_replaced) > 0:
            kb_replaced[["Walmart Product Type", "Walmart Category", "BSR分布",
                           "推荐Amazon路径", "LLM判定", "LLM理由"]].to_excel(
                writer, sheet_name="KB覆盖明细", index=False)

        # 高可信速查
        quick = df[df["映射置信度"].isin(["真实_高", "真实_纠正", "LLM_KB高"])].copy()
        quick[["Walmart Category", "Walmart PTG", "Walmart Product Type",
                "推荐Amazon BSR类目", "推荐Amazon路径", "映射置信度", "映射来源"]].to_excel(
            writer, sheet_name="高可信速查", index=False)

    print(f"\n✓ v11 保存: {output_path}")


# ═══════════════════════════════════════════════════════════════════
#  main
# ═══════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--wm", required=True)
    parser.add_argument("--amz", required=True)
    parser.add_argument("--v3", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--model", default="qwen-plus", choices=list(MODEL_PRICING.keys()))
    parser.add_argument("--concurrency", type=int, default=100)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--reset", action="store_true")
    args = parser.parse_args()

    api_key = os.getenv("DASHSCOPE_API_KEY")
    if not api_key:
        print("请 export DASHSCOPE_API_KEY=sk-xxx")
        return

    if args.reset and CKPT_PATH.exists():
        CKPT_PATH.unlink()

    print("=" * 65)
    print("   v11 类目映射生成器")
    print("   (真实商品标题 + BSR 分布 → LLM 语义验证)")
    print("=" * 65)

    hierarchy = load_pt_hierarchy()
    compliance = load_v3_compliance(args.v3)
    pt_samples, merged = build_pt_samples(args.wm, args.amz)

    all_pts = sorted(set(hierarchy.keys()) | set(pt_samples.keys()))
    print(f"\n[阶段 B] 总计需要 LLM 处理: {len(all_pts)} 个 PT")
    print(f"  - 有真实数据 (verify 模式): {len(pt_samples)}")
    print(f"  - 无真实数据 (KB 模式): {len(all_pts) - len(pt_samples)}")

    done = load_ckpt() if args.resume else {}
    if done:
        print(f"  - 从 checkpoint 恢复: {len(done)} 条")

    llm_results, t_in, t_out, cost = asyncio.run(
        run_batch(all_pts, hierarchy, pt_samples, args, api_key, done)
    )

    print("\n[阶段 C] 合并 + 合规注入...")
    df = build_final_df(hierarchy, pt_samples, llm_results, compliance)

    metadata = {
        "ts": time.strftime("%Y-%m-%d %H:%M"),
        "model": args.model,
        "cost": cost,
    }
    write_excel(df, args.output, metadata)

    total = len(df)
    real_confirmed = len(df[df["映射来源"] == "真实_LLM确认"])
    real_corrected = len(df[df["映射来源"] == "真实_LLM纠正"])
    real_kb = len(df[df["映射来源"] == "真实_KB覆盖"])
    real_fallback = len(df[df["映射来源"] == "真实_频率兜底"])

    print(f"\n{'=' * 65}\n  v11 最终统计\n{'=' * 65}")
    print(f"  总 PT:          {total:,}")
    print(f"  真实_LLM确认:    {real_confirmed:,} (频率最高 LLM 认可)")
    print(f"  真实_LLM纠正:    {real_corrected:,} (LLM 选分布内其他项)")
    print(f"  真实_KB覆盖:    {real_kb:,} (LLM 用官方 KB 替换)")
    print(f"  真实_频率兜底:  {real_fallback:,} (LLM 无响应)")
    print(f"  LLM_KB:         {len(df[df['映射来源']=='LLM_KB']):,}")
    print(f"  无映射/受限:    {len(df[df['映射来源'].isin(['无映射','受限类目','Amazon无对应'])]):,}")
    print(f"  LLM 费用:       ¥{cost:.3f}")


if __name__ == "__main__":
    main()
