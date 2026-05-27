#!/usr/bin/env python3
"""
LLM 类目映射增强脚本 (v8 → v9)
==============================

使用阿里云 DashScope (Qwen) 对 v8 中的 v3保留/域内低 条目做语义重匹配。

用法:
    export DASHSCOPE_API_KEY=sk-xxxxx
    python3 llm_enhance_mapping.py \
        --input  ~/Downloads/Amazon_to_Walmart_Category_Mapping_v8.xlsx \
        --amz    ~/Downloads/亚马逊数据.csv \
        --output ~/Downloads/Amazon_to_Walmart_Category_Mapping_v9.xlsx \
        [--targets v3保留,域内低]  \
        [--model qwen-plus]         \
        [--max-candidates 40]       \
        [--limit 100]   # 仅测试前N条，留空跑全部

特性:
  - OpenAI 兼容 SDK (Qwen)
  - JSON 结构化输出
  - 候选集按 v3 L1 域过滤 + 邻近 L1 补充
  - 断点续跑（checkpoint 文件）
  - 失败自动重试
  - 进度条 + 用量统计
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
from openai import OpenAI, AsyncOpenAI
from tqdm import tqdm
from tqdm.asyncio import tqdm as atqdm

# ═══════════════════════════════════════════════════════════════════
#  配置
# ═══════════════════════════════════════════════════════════════════

DASHSCOPE_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
CHECKPOINT_PATH = Path("/tmp/llm_mapping_checkpoint.jsonl")

# Qwen 模型价格 (元/千token, 2026参考价)
MODEL_PRICING = {
    "qwen-max":    (0.024, 0.096),
    "qwen-plus":   (0.0008, 0.002),
    "qwen-turbo":  (0.0003, 0.0006),
    "qwen-flash":  (0.00015, 0.0006),
}


# ═══════════════════════════════════════════════════════════════════
#  加载 Amazon 叶子类目
# ═══════════════════════════════════════════════════════════════════

def load_amazon_leaves(amz_path):
    """加载 Amazon 采集数据，建立叶子 → 信息映射，并按 L1 分组"""
    print(f"加载 Amazon 数据: {amz_path}")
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

    # 按 L1 分组
    by_l1 = defaultdict(list)
    for leaf, info in leaf_info.items():
        by_l1[info["l1"]].append((leaf, info))

    # 每个 L1 内按 count 降序
    for l1 in by_l1:
        by_l1[l1].sort(key=lambda x: -x[1]["count"])

    print(f"  Amazon 叶子: {len(leaf_info)} 个, L1 域: {len(by_l1)} 个")
    return leaf_info, dict(by_l1)


# ═══════════════════════════════════════════════════════════════════
#  构建候选集
# ═══════════════════════════════════════════════════════════════════

# v3 的 L1 命名 → Amazon 实际数据里的 L1 (亚马逊数据.csv 的命名)
# 有些 v3 L1 在 Amazon 数据中不存在或归属不同，这里做兼容
V3_TO_AMZ_L1 = {
    "Beauty & Personal Care":       ["Health & Household"],
    "Baby":                          ["Baby Products"],
    "Camera & Photo":                ["Electronics"],
    "Garden & Outdoor":              ["Patio, Lawn & Garden"],
    "Electronics / Sports & Outdoors": ["Electronics", "Sports & Outdoors"],
    # 以下 Amazon 数据里没有，返回空，会自动走全域关键词搜索
    "Books":                          [],
    "Movies & TV":                    [],
    "Music":                          [],
    "Software":                       [],
    "Video Games":                    [],
    "Collectibles & Fine Art":        [],
    "Gift Cards":                     [],
}


def build_candidates(pt_name, v3_l1, by_l1, max_total=40):
    """
    为一个 PT 构建候选 Amazon 叶子列表。
    优先策略:
      1. 将 v3 的 L1 映射到 Amazon 实际 L1（处理命名差异）
      2. 在目标 L1 内做关键词过滤（相关性高的优先）
      3. 补充: 全域搜索含 PT 关键词的叶子
    """
    candidates = []
    seen = set()

    pt_lower = pt_name.lower()
    # 提取 PT 的有意义词（>=3字母，去除常见停用词）
    stop = {"the", "and", "for", "with", "other", "all", "set", "sets",
            "pack", "size", "type", "small", "large", "mini", "extra", "mens", "womens"}
    pt_words = set(re.findall(r"[a-z]{3,}", pt_lower)) - stop

    # 1. 确定目标 L1 列表（v3 L1 可能需要映射）
    target_l1s = V3_TO_AMZ_L1.get(v3_l1, [v3_l1]) if v3_l1 in V3_TO_AMZ_L1 else [v3_l1]
    # 如果映射后为空，说明 Amazon 数据无此 L1，走全域
    if not target_l1s or (len(target_l1s) == 1 and not target_l1s[0]):
        target_l1s = []

    # 2. 在目标 L1 内按相关性排序
    def score_leaf(leaf):
        """对叶子名做相关性打分"""
        leaf_words = set(re.findall(r"[a-z]{3,}", leaf.lower())) - stop
        if not pt_words or not leaf_words:
            return 0
        overlap = pt_words & leaf_words
        if not overlap:
            return 0
        # 越多词重叠越高分
        return len(overlap) / max(len(pt_words), len(leaf_words)) + 0.01 * len(overlap)

    # 2a. 目标 L1 域内: 相关的优先
    for target_l1 in target_l1s:
        if target_l1 not in by_l1:
            continue
        leaves = by_l1[target_l1]
        scored = [(score_leaf(leaf), leaf, info) for leaf, info in leaves]
        relevant = sorted([s for s in scored if s[0] > 0], reverse=True)
        # 相关的前 20 个 + 该 L1 top 产品数前 10 个（保底）
        for _, leaf, info in relevant[:20]:
            if leaf not in seen and len(candidates) < max_total - 5:
                candidates.append((leaf, info))
                seen.add(leaf)
        # 该 L1 的热门叶子（按商品数）作为保底
        top_by_count = sorted(leaves, key=lambda x: -x[1]["count"])[:10]
        for leaf, info in top_by_count:
            if leaf not in seen and len(candidates) < max_total - 5:
                candidates.append((leaf, info))
                seen.add(leaf)

    # 3. 全域关键词搜索（补充，防止 v3 L1 映射后也错）
    if pt_words and len(candidates) < max_total:
        global_scored = []
        for l1, leaves in by_l1.items():
            if l1 in target_l1s:
                continue  # 跳过已处理的
            for leaf, info in leaves[:80]:  # 每 L1 top80
                s = score_leaf(leaf)
                if s > 0:
                    global_scored.append((s, leaf, info))
        global_scored.sort(reverse=True)
        for _, leaf, info in global_scored:
            if len(candidates) >= max_total:
                break
            if leaf not in seen:
                candidates.append((leaf, info))
                seen.add(leaf)

    return candidates[:max_total]


# ═══════════════════════════════════════════════════════════════════
#  Qwen 调用
# ═══════════════════════════════════════════════════════════════════

SYSTEM_PROMPT = """你是一位沃尔玛(Walmart)和亚马逊(Amazon)美国站类目体系专家。
你的任务是为给定的 Walmart Product Type 找到最匹配的 Amazon 类目。

你有两种可能的答案来源：
【A】候选列表：从提供的候选叶子类目里选（有我们的采集数据支撑）
【B】自有知识：如果候选列表没有合适的，用你对 Amazon 类目体系的知识给出标准路径（标记 source=KB）

规则：
1. 优先从候选列表选，这样可信度高
2. 候选列表都不合适时，不要强行选——宁可用自有知识给标准答案
3. 考虑产品语义、用途、目标用户，不只看字面相似
4. 注意"歧义词陷阱"：
   - Conditioners 在美容类是护发素，在家电类是空调
   - Pumps 在鞋类是高跟鞋，在工业类是泵
   - Cell 在电子类是电池，在科研类是细胞
   - 必须看 Walmart 层级 (Category > PTG > PT) 来消歧
5. source 字段:
   - "候选"：从候选列表选
   - "KB"：你基于 Amazon 官方类目体系推断
   - null：确定无合理映射
6. confidence 参考:
   - 0.95+ : 候选中有完美匹配 或 KB 中有官方对应
   - 0.7-0.9 : 候选中近似匹配 或 KB 中高度相关
   - 0.5-0.7 : 有一定关联但不精确
   - <0.5 : 勉强相关

输出严格 JSON 格式，不要 markdown 代码块。"""


def build_user_prompt(pt_info, candidates):
    """构造单次查询的 user prompt"""
    pt = pt_info["pt"]
    category = pt_info["category"]
    ptg = pt_info["ptg"]
    v3_l1 = pt_info["v3_l1"]
    v3_l2 = pt_info["v3_l2"]
    v3_l3 = pt_info["v3_l3"]

    if candidates:
        candidates_text = "\n".join(
            f'{i+1}. "{leaf}" - 路径: {info["path"]} (样本{info["count"]}个)'
            for i, (leaf, info) in enumerate(candidates)
        )
        cand_section = f"# 候选 Amazon 叶子类目（共{len(candidates)}个，来自我们的采集数据）\n{candidates_text}"
    else:
        cand_section = "# 候选 Amazon 叶子类目\n（暂无 —— 我们的采集数据未覆盖此品类，请使用你的 Amazon 类目知识给出标准答案）"

    return f"""# Walmart Product Type 待映射
名称: {pt}
完整层级: {category} > {ptg} > {pt}

v3 旧版猜测（可能错，仅供参考）:
  L1: {v3_l1}
  L2: {v3_l2}
  L3: {v3_l3}

{cand_section}

# 输出 JSON 格式
{{
  "best_match": "匹配的类目叶子名 (候选列表里的) 或 Amazon 官方叶子类目名 (你的KB)，找不到就 null",
  "best_match_path": "完整 Amazon 路径如 'Beauty & Personal Care > Hair Care > Hair Conditioners'",
  "source": "候选 | KB | null",
  "confidence": 0.0-1.0,
  "reasoning": "中文简短理由，不超过50字",
  "second_choice": "备选答案或null"
}}"""


def call_qwen(client, model, pt_info, candidates, max_retries=3):
    """同步调用 Qwen API"""
    user_prompt = build_user_prompt(pt_info, candidates)
    for attempt in range(max_retries):
        try:
            resp = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                response_format={"type": "json_object"},
                temperature=0.1,
                max_tokens=300,
            )
            return json.loads(resp.choices[0].message.content), resp.usage.prompt_tokens, resp.usage.completion_tokens
        except json.JSONDecodeError as e:
            if attempt == max_retries - 1:
                return {"best_match": None, "confidence": 0, "reasoning": f"JSON解析失败: {e}"}, 0, 0
            time.sleep(1)
        except Exception as e:
            err = str(e)
            if "rate" in err.lower() or "429" in err:
                time.sleep(2 ** attempt)
                continue
            if attempt == max_retries - 1:
                return {"best_match": None, "confidence": 0, "reasoning": f"API错误: {err[:60]}"}, 0, 0
            time.sleep(1)
    return None, 0, 0


async def call_qwen_async(client, model, pt_info, candidates, sem, max_retries=3):
    """异步调用 Qwen API，带并发控制"""
    user_prompt = build_user_prompt(pt_info, candidates)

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
                content = resp.choices[0].message.content
                result = json.loads(content)
                return result, resp.usage.prompt_tokens, resp.usage.completion_tokens
            except json.JSONDecodeError as e:
                if attempt == max_retries - 1:
                    return {"best_match": None, "confidence": 0, "reasoning": f"JSON解析失败: {str(e)[:40]}"}, 0, 0
                await asyncio.sleep(1)
            except Exception as e:
                err = str(e)
                if "rate" in err.lower() or "429" in err:
                    # 限流指数退避
                    await asyncio.sleep(min(2 ** attempt, 10))
                    continue
                if attempt == max_retries - 1:
                    return {"best_match": None, "confidence": 0, "reasoning": f"API错误: {err[:60]}"}, 0, 0
                await asyncio.sleep(1)
    return None, 0, 0


# ═══════════════════════════════════════════════════════════════════
#  执行器（串行/并发）
# ═══════════════════════════════════════════════════════════════════

_checkpoint_lock = threading.Lock()


def _make_pt_info(row):
    return {
        "pt": row["Walmart Product Type"],
        "category": row.get("Walmart Category", ""),
        "ptg": row.get("Walmart PTG (Product Type Group)", ""),
        "v3_l1": row.get("推荐Amazon L1", ""),
        "v3_l2": row.get("推荐Amazon L2", ""),
        "v3_l3": row.get("推荐Amazon L3", ""),
    }


def _build_record(idx, pt_info, result, tok_in, tok_out, leaf_info):
    best = result.get("best_match") if result else None
    if best and not result.get("best_match_path"):
        info = leaf_info.get(best)
        if info:
            result["best_match_path"] = info["path"]
    return {
        "pt": pt_info["pt"], "idx": int(idx),
        "best_match": best,
        "best_match_path": result.get("best_match_path") if result else None,
        "source": result.get("source", "") if result else "",
        "confidence": result.get("confidence", 0) if result else 0,
        "reasoning": result.get("reasoning", "") if result else "",
        "second_choice": result.get("second_choice") if result else None,
        "tokens_in": tok_in, "tokens_out": tok_out,
    }


def run_sequential(targets_todo, done, leaf_info, by_l1, args, api_key):
    """串行执行"""
    client = OpenAI(api_key=api_key, base_url=DASHSCOPE_BASE_URL)
    results = list(done.values())
    total_in = total_out = 0
    in_price, out_price = MODEL_PRICING[args.model]

    pbar = tqdm(targets_todo.iterrows(), total=len(targets_todo), desc="LLM 匹配")
    for idx, row in pbar:
        pt_info = _make_pt_info(row)
        candidates = build_candidates(pt_info["pt"], pt_info["v3_l1"], by_l1, args.max_candidates)
        result, tok_in, tok_out = call_qwen(client, args.model, pt_info, candidates)
        total_in += tok_in
        total_out += tok_out
        record = _build_record(idx, pt_info, result, tok_in, tok_out, leaf_info)
        results.append(record)
        save_checkpoint(record)
        cost = (total_in * in_price + total_out * out_price) / 1000
        best = record.get("best_match")
        pbar.set_postfix(cost=f"¥{cost:.3f}", match=(best[:20] if best else "无"))
    return results, total_in, total_out


async def run_concurrent(targets_todo, done, leaf_info, by_l1, args, api_key):
    """高并发异步执行"""
    client = AsyncOpenAI(
        api_key=api_key,
        base_url=DASHSCOPE_BASE_URL,
        timeout=60.0,
        max_retries=0,  # 我们自己在 call_qwen_async 里处理
    )
    sem = asyncio.Semaphore(args.concurrency)
    results = list(done.values())
    total_in = 0
    total_out = 0
    in_price, out_price = MODEL_PRICING[args.model]
    done_count = [0]
    lock = asyncio.Lock()

    print(f"\n并发模式启动: {args.concurrency} 并发")
    pbar = tqdm(total=len(targets_todo), desc=f"并发={args.concurrency}")

    async def process_one(idx, row):
        nonlocal total_in, total_out
        pt_info = _make_pt_info(row)
        candidates = build_candidates(pt_info["pt"], pt_info["v3_l1"], by_l1, args.max_candidates)
        result, tok_in, tok_out = await call_qwen_async(
            client, args.model, pt_info, candidates, sem
        )
        async with lock:
            total_in += tok_in
            total_out += tok_out
            done_count[0] += 1
        record = _build_record(idx, pt_info, result, tok_in, tok_out, leaf_info)
        save_checkpoint(record)
        pbar.update(1)
        if done_count[0] % 50 == 0:
            cost = (total_in * in_price + total_out * out_price) / 1000
            best = record.get("best_match")
            pbar.set_postfix(cost=f"¥{cost:.3f}", last=(best[:15] if best else "无"))
        return record

    tasks = [process_one(idx, row) for idx, row in targets_todo.iterrows()]
    batch_results = await asyncio.gather(*tasks, return_exceptions=True)
    pbar.close()

    for r in batch_results:
        if isinstance(r, dict):
            results.append(r)
        elif isinstance(r, Exception):
            print(f"  任务异常: {type(r).__name__}: {r}")

    await client.close()
    return results, total_in, total_out


# ═══════════════════════════════════════════════════════════════════
#  主流程 - checkpoint
# ═══════════════════════════════════════════════════════════════════


def load_checkpoint():
    """加载已处理的 PT 结果"""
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
    """线程安全的增量保存"""
    with _checkpoint_lock:
        with open(CHECKPOINT_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")


def main():
    parser = argparse.ArgumentParser(description="用 Qwen 增强 v8 类目映射表")
    parser.add_argument("--input", required=True, help="v8 Excel 路径")
    parser.add_argument("--amz", required=True, help="亚马逊数据.csv 路径")
    parser.add_argument("--output", required=True, help="输出 v9 Excel 路径")
    parser.add_argument("--targets", default="v3保留,域内低",
                        help="需处理的置信度类型,逗号分隔")
    parser.add_argument("--model", default="qwen-plus",
                        choices=list(MODEL_PRICING.keys()), help="Qwen 模型")
    parser.add_argument("--max-candidates", type=int, default=40, help="每条候选数")
    parser.add_argument("--limit", type=int, default=None, help="仅测试前 N 条")
    parser.add_argument("--resume", action="store_true", help="从 checkpoint 继续")
    parser.add_argument("--reset", action="store_true", help="清除 checkpoint 重跑")
    parser.add_argument("--concurrency", type=int, default=1,
                        help="并发数 (默认1=串行; 推荐 50-200)")
    args = parser.parse_args()

    api_key = os.getenv("DASHSCOPE_API_KEY")
    if not api_key:
        print("错误: 请设置环境变量 DASHSCOPE_API_KEY")
        return

    if args.reset and CHECKPOINT_PATH.exists():
        CHECKPOINT_PATH.unlink()
        print("Checkpoint 已清除")

    print("=" * 60)
    print(f"  LLM 类目映射增强 (v8 → v9)")
    print("=" * 60)
    print(f"  模型:        {args.model}")
    print(f"  输入 v8:     {args.input}")
    print(f"  Amazon 数据: {args.amz}")
    print(f"  输出 v9:     {args.output}")
    print(f"  处理目标:    {args.targets}")
    print("=" * 60)

    # 加载 Amazon 候选
    leaf_info, by_l1 = load_amazon_leaves(args.amz)

    # 加载 v8
    print(f"\n加载 v8 映射表...")
    df = pd.read_excel(args.input, sheet_name="完整映射表")
    print(f"  总行数: {len(df)}")

    # 筛选目标
    target_confs = [t.strip() for t in args.targets.split(",")]
    targets = df[df["映射置信度"].isin(target_confs)].copy()
    print(f"  待处理 ({args.targets}): {len(targets)} 条")

    if args.limit:
        targets = targets.head(args.limit)
        print(f"  限制测试前 {args.limit} 条")

    # 加载 checkpoint
    done = load_checkpoint() if args.resume else {}
    if done:
        print(f"  已从 checkpoint 恢复 {len(done)} 条")
    elif CHECKPOINT_PATH.exists() and not args.resume:
        print(f"  警告: 存在历史 checkpoint，忽略中。用 --resume 继续 或 --reset 清除")

    # 过滤出需要处理的 targets（排除已在 checkpoint 的）
    targets_todo = targets[~targets["Walmart Product Type"].isin(done.keys())]
    print(f"  待处理: {len(targets_todo)} 条 (已跳过 checkpoint {len(targets) - len(targets_todo)})")

    if len(targets_todo) == 0:
        print("  所有条目已在 checkpoint 中，直接合并结果")
        results = list(done.values())
        total_in = total_out = 0
    elif args.concurrency <= 1:
        # ── 串行模式 ──
        results, total_in, total_out = run_sequential(targets_todo, done, leaf_info, by_l1, args, api_key)
    else:
        # ── 并发模式 ──
        results, total_in, total_out = asyncio.run(
            run_concurrent(targets_todo, done, leaf_info, by_l1, args, api_key)
        )

    in_price, out_price = MODEL_PRICING[args.model]
    print(f"\n✓ LLM 处理完成")
    print(f"  结果总数: {len(results)} 条")
    print(f"  Token 用量: input={total_in:,}, output={total_out:,}")
    print(f"  费用估算:   ¥{(total_in * in_price + total_out * out_price) / 1000:.3f}")

    # ═══════ 合并回 v8 生成 v9 ═══════
    print("\n合并结果回主表...")
    result_map = {r["pt"]: r for r in results}
    updates = 0
    low_conf = 0

    for idx, row in df.iterrows():
        pt = row["Walmart Product Type"]
        r = result_map.get(pt)
        if not r or not r.get("best_match"):
            continue

        conf = r.get("confidence", 0)
        if conf < 0.5:
            low_conf += 1
            continue

        leaf = r["best_match"]
        info = leaf_info.get(leaf)
        source = r.get("source", "")

        # 场景 A: LLM 从候选选出，有采集数据佐证 → LLM增强_候选
        if info:
            df.at[idx, "推荐Amazon L1"] = info["l1"]
            df.at[idx, "推荐Amazon L2"] = info["l2"]
            df.at[idx, "推荐Amazon L3"] = info["l3"]
            df.at[idx, "推荐Amazon BSR类目"] = leaf
            df.at[idx, "映射来源"] = "LLM增强_候选"
        # 场景 B: LLM 用自有知识推断，无采集数据 → LLM增强_KB
        elif r.get("best_match_path"):
            path = r["best_match_path"]
            parts = [p.strip() for p in path.split(">") if p.strip()]
            df.at[idx, "推荐Amazon L1"] = parts[0] if len(parts) > 0 else ""
            df.at[idx, "推荐Amazon L2"] = parts[1] if len(parts) > 1 else ""
            df.at[idx, "推荐Amazon L3"] = parts[2] if len(parts) > 2 else (parts[1] if len(parts) > 1 else "")
            df.at[idx, "推荐Amazon BSR类目"] = leaf
            df.at[idx, "映射来源"] = "LLM增强_KB"
        else:
            continue

        if conf >= 0.85:
            df.at[idx, "映射置信度"] = "LLM高"
        elif conf >= 0.70:
            df.at[idx, "映射置信度"] = "LLM中"
        else:
            df.at[idx, "映射置信度"] = "LLM低"

        df.at[idx, "备注"] = f'Qwen({source}): {r.get("reasoning", "")}'
        updates += 1

    print(f"  应用更新: {updates} 条 (置信度>=0.5)")
    print(f"  跳过低置信: {low_conf} 条 (<0.5)")

    # 写出 v9
    print(f"\n写出 v9 Excel...")
    total = len(df)
    with pd.ExcelWriter(args.output, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="完整映射表", index=False)

        # 汇总
        summary = [
            {"指标": "总 PT 数", "数值": total},
            {"指标": "真实数据", "数值": len(df[df["映射来源"] == "真实数据"])},
            {"指标": "LLM 增强(候选)", "数值": len(df[df["映射来源"] == "LLM增强_候选"])},
            {"指标": "LLM 增强(KB)", "数值": len(df[df["映射来源"] == "LLM增强_KB"])},
            {"指标": "语义增强", "数值": len(df[df["映射来源"] == "语义增强"])},
            {"指标": "域内BSR推断", "数值": len(df[df["映射来源"] == "域内BSR推断"])},
            {"指标": "v3 保留", "数值": len(df[df["映射来源"] == "v3推测"])},
            {"指标": "", "数值": ""},
            {"指标": "LLM 模型", "数值": args.model},
            {"指标": "LLM 结果条数", "数值": len(results)},
            {"指标": "LLM 总费用", "数值": f"¥{(total_in * in_price + total_out * out_price) / 1000:.3f}"},
        ]
        for conf, cnt in df["映射置信度"].value_counts().items():
            summary.append({"指标": f"置信度-{conf}", "数值": f"{cnt} ({cnt/total:.1%})"})
        pd.DataFrame(summary).to_excel(writer, sheet_name="置信度汇总", index=False)

        # LLM 推理明细
        llm_detail = pd.DataFrame([{
            "Walmart PT": r["pt"],
            "LLM 选择": r.get("best_match", ""),
            "LLM 路径": r.get("best_match_path", ""),
            "置信度": r.get("confidence", 0),
            "理由": r.get("reasoning", ""),
            "备选": r.get("second_choice", ""),
        } for r in results if r.get("best_match")])
        if len(llm_detail) > 0:
            llm_detail.to_excel(writer, sheet_name="LLM推理明细", index=False)

        # 高中置信度速查
        quick = df[df["映射置信度"].isin(["高", "中", "语义高", "LLM高", "LLM中"])].copy()
        quick = quick[["Walmart Category", "Walmart Product Type",
                        "推荐Amazon BSR类目", "映射置信度", "映射来源"]]
        quick.to_excel(writer, sheet_name="高中置信度速查", index=False)

    print(f"\n✓ v9 已保存: {args.output}")
    print(f"  v3 保留:    {len(df[df['映射来源']=='v3推测']):,} ({len(df[df['映射来源']=='v3推测'])/total:.1%})")
    print(f"  非v3覆盖:   {total - len(df[df['映射来源']=='v3推测']):,} ({(total - len(df[df['映射来源']=='v3推测']))/total:.1%})")


if __name__ == "__main__":
    main()
