#!/usr/bin/env python3
"""
合规字段增强脚本 (v11 → v12)
===============================

基于 walmart_compliance_kb.md 知识库，用 LLM 为每个 PT 重写合规字段：
  - 销售资质要求：无特殊限制 / 需Walmart审批 / 禁售 / 受限类目
  - 所需认证/文件：按法规精确列出（CPSIA/FCC/UL/FDA/Prop65 等）
  - IP侵权风险：低/中/高 + 具体品牌风险说明
  - 合规说明：州级法规、特殊标签、召回历史、禁售子条款

关键设计：
  - 把合规 KB 作为 system prompt（用 prompt caching）
  - 每个 PT 调用 Qwen 生成结构化 JSON
  - 对明确禁售的 PT 标记 status=prohibited

用法:
    export DASHSCOPE_API_KEY=sk-xxx
    python3 compliance_enrichment.py \
        --input  ~/Downloads/Amazon_to_Walmart_Category_Mapping_v11.xlsx \
        --kb     walmart_compliance_kb.md \
        --output ~/Downloads/Amazon_to_Walmart_Category_Mapping_v12.xlsx \
        --concurrency 100
"""

import os
import json
import time
import asyncio
import argparse
import threading
from pathlib import Path

import pandas as pd
from openai import AsyncOpenAI
from tqdm import tqdm

DASHSCOPE_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
CKPT_PATH = Path("/tmp/v12_compliance_checkpoint.jsonl")

MODEL_PRICING = {
    "qwen-max":    (0.024, 0.096),
    "qwen-plus":   (0.0008, 0.002),
    "qwen-turbo":  (0.0003, 0.0006),
    "qwen-flash":  (0.00015, 0.0006),
}

_ckpt_lock = threading.Lock()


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
#  System Prompt（含完整合规 KB，用 prompt caching）
# ═══════════════════════════════════════════════════════════════════

def build_system_prompt(kb_text):
    return f"""你是 Walmart Marketplace 美国站合规专家。
基于下方的 Walmart 官方合规知识库，为给定的 Walmart Product Type 精确填写合规字段。

输出 4 个字段（严格 JSON 格式）：

1. **sales_qualification** (销售资质要求): 选择一个
   - "禁售" — 命中 KB §一 完全禁售品类
   - "需Walmart审批" — 命中 §二 受限/门禁类目
   - "需FinCEN AML审批" — 珠宝/贵金属/硬币类 > $10K
   - "附条件允许" — 有特殊年龄/标签/剂量限制
   - "无特殊限制" — 正常销售

2. **certifications** (所需认证/文件): 数组 of string，按联邦法规要求
   - 儿童用品 (<12岁): ["CPSIA General Certificate of Conformity (GCC)"]
   - 玩具: 加 ["ASTM F963-23 测试报告", "Small Parts Warning (<3岁)"]
   - 电子无线: ["FCC Part 15 Certification / Declaration of Conformity"]
   - 电气产品: ["UL 认证", "ETL Listed (可替代)"]
   - 化妆品 (2025-07 生效): ["FDA MoCRA 产品 Listing", "Responsible Person 声明"]
   - 膳食补剂: ["FDA 设施注册", "DSHEA 标签合规声明", "GMP 证书"]
   - 宠物食品: ["FDA 宠物食品设施注册", "AAFCO 营养充分性声明"]
   - 宠物补剂: ["NASC Quality Seal"]
   - 食品: ["FDA 食品设施注册", "Nutrition Facts Panel", "FALCPA 过敏原标签(含芝麻)"]
   - 医疗器械: ["FDA 510(k) Clearance 或 Exemption"]
   - 激光产品: ["FDA 21 CFR 1040 合规声明"]
   - 农药/杀虫: ["EPA 注册号", "SDS"]
   - 含 EPR 电子产品: ["州级 EPR 注册"]
   - 服装纺织: ["FTC 16 CFR 303 纤维含量标签", "16 CFR 300 羊毛标签（如适用）", "16 CFR 1610 易燃性测试"]
   - 睡衣 (<14岁): ["16 CFR 1615/1616 阻燃测试"]
   - 地毯/地垫: ["16 CFR 1630/1631 阻燃测试"]
   - 床垫: ["16 CFR 1632/1633 阻燃测试"]
   - 珠宝 (0-12岁): ["ASTM F2923 儿童珠宝安全标准"]
   - 珠宝 (成人): ["FTC Jewelry Guides 16 CFR 23 合规"]
   - 锂电池产品: ["UL 2054/2271/2272", "UN 38.3 运输测试"]
   - 如适用 Prop65: ["加州 Prop 65 警告标签"]
   - 纯服饰非童: []（无特殊）
   - 如果无要求: []

3. **ip_risk** (IP侵权风险):
   - "高" — 大牌 knock-off 高发品类（服装鞋帽/名牌包/电子配件/卡通 IP 玩具）
   - "中" — 中等（中档品牌、设计专利品）
   - "低" — 通用商品

4. **compliance_notes** (合规说明): 文本，列出必须注意的要点
   格式："(州/法规): 具体要求; (风险): 风险点; (禁售子条款): 说明"
   示例："Prop 65: 含铅/镉塑料需警告; Washington CSPA: <13岁产品铅<90ppm; Nike/Adidas 仿制风险极高，需品牌授权书"
   如无特殊: "无特殊合规要求"

—— 合规 KB 开始 ——
{kb_text}
—— 合规 KB 结束 ——

严格输出 JSON，不要 markdown 代码块。"""


def build_user_prompt(pt, category, ptg, amazon_path, ip_risk_hint=None):
    hint = f"\n(v3 历史 IP 风险参考: {ip_risk_hint})" if ip_risk_hint else ""
    return f"""# 为以下 Walmart PT 生成合规字段

Walmart Product Type: {pt}
层级: {category} > {ptg} > {pt}
映射的 Amazon 路径: {amazon_path}{hint}

输出 JSON:
{{
  "sales_qualification": "...",
  "certifications": [...],
  "ip_risk": "高|中|低",
  "compliance_notes": "..."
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
                    max_tokens=500,
                )
                return json.loads(resp.choices[0].message.content), resp.usage.prompt_tokens, resp.usage.completion_tokens
            except json.JSONDecodeError:
                if attempt == retries - 1:
                    return None, 0, 0
                await asyncio.sleep(1)
            except Exception as e:
                err = str(e)
                if "rate" in err.lower() or "429" in err:
                    await asyncio.sleep(min(2 ** attempt, 15))
                    continue
                if attempt == retries - 1:
                    return None, 0, 0
                await asyncio.sleep(1)
    return None, 0, 0


async def run_batch(pts_to_process, kb_text, args, api_key, done):
    system_prompt = build_system_prompt(kb_text)
    print(f"  System prompt 长度: {len(system_prompt):,} 字符（含 KB）")

    client = AsyncOpenAI(
        api_key=api_key, base_url=DASHSCOPE_BASE_URL,
        timeout=120.0, max_retries=0,
    )
    sem = asyncio.Semaphore(args.concurrency)
    total_in = total_out = 0
    lock = asyncio.Lock()
    pbar = tqdm(total=len(pts_to_process), desc=f"合规增强 并发={args.concurrency}")

    async def process_one(pt_row):
        nonlocal total_in, total_out
        pt = pt_row["pt"]
        if pt in done:
            pbar.update(1)
            return done[pt]

        user_prompt = build_user_prompt(
            pt, pt_row["category"], pt_row["ptg"],
            pt_row["amazon_path"], pt_row.get("ip_risk_hint", ""),
        )
        result, t_in, t_out = await call_llm(client, args.model, system_prompt, user_prompt, sem)
        async with lock:
            total_in += t_in
            total_out += t_out
        record = {"pt": pt}
        if result:
            record.update(result)
        save_ckpt(record)
        pbar.update(1)
        return record

    tasks = [process_one(r) for r in pts_to_process]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    pbar.close()
    await client.close()

    in_price, out_price = MODEL_PRICING[args.model]
    cost = (total_in * in_price + total_out * out_price) / 1000
    print(f"\n  Token: in={total_in:,}, out={total_out:,} | 费用=¥{cost:.3f}")
    return {r["pt"]: r for r in results if isinstance(r, dict)}, total_in, total_out, cost


# ═══════════════════════════════════════════════════════════════════
#  main
# ═══════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, help="v11 Excel 路径")
    parser.add_argument("--kb", default="walmart_compliance_kb.md")
    parser.add_argument("--output", required=True)
    parser.add_argument("--model", default="qwen-plus", choices=list(MODEL_PRICING.keys()))
    parser.add_argument("--concurrency", type=int, default=100)
    parser.add_argument("--limit", type=int, default=None)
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
    print("   合规字段增强 (v11 → v12)")
    print("=" * 65)

    # 加载 KB
    with open(args.kb, "r", encoding="utf-8") as f:
        kb_text = f.read()
    print(f"✓ 加载合规 KB: {len(kb_text):,} 字符")

    # 加载 v11
    df = pd.read_excel(args.input, sheet_name="完整映射表")
    print(f"✓ 加载 v11: {len(df)} 行")

    # 准备数据
    pts_to_process = []
    for idx, row in df.iterrows():
        pts_to_process.append({
            "idx": idx,
            "pt": row["Walmart Product Type"],
            "category": row.get("Walmart Category", ""),
            "ptg": row.get("Walmart PTG", ""),
            "amazon_path": row.get("推荐Amazon路径", ""),
            "ip_risk_hint": row.get("IP侵权风险", ""),
        })

    if args.limit:
        pts_to_process = pts_to_process[:args.limit]
        print(f"  限制测试前 {args.limit} 条")

    done = load_ckpt() if args.resume else {}
    if done:
        print(f"  checkpoint 恢复: {len(done)} 条")

    # 并发调用 LLM
    results, total_in, total_out, cost = asyncio.run(
        run_batch(pts_to_process, kb_text, args, api_key, done)
    )

    # 合并回 df
    print("\n  合并结果...")

    # 把合规列强制转 object dtype（避免 pandas 类型错误）
    for col in ["销售资质要求", "所需认证/文件", "IP侵权风险", "合规说明"]:
        if col in df.columns:
            df[col] = df[col].astype(object)

    updated = 0
    prohibited_count = 0
    gated_count = 0
    for idx, row in df.iterrows():
        pt = row["Walmart Product Type"]
        r = results.get(pt)
        if not r:
            continue

        sq = r.get("sales_qualification", "")
        certs = r.get("certifications", [])
        ip_risk = r.get("ip_risk", "")
        notes = r.get("compliance_notes", "")

        df.at[idx, "销售资质要求"] = sq
        df.at[idx, "所需认证/文件"] = " | ".join(certs) if isinstance(certs, list) else str(certs)
        df.at[idx, "IP侵权风险"] = ip_risk
        df.at[idx, "合规说明"] = notes

        if "禁售" in sq:
            prohibited_count += 1
        elif "审批" in sq or "受限" in sq:
            gated_count += 1

        updated += 1

    print(f"  更新 {updated}/{len(df)} 条")
    print(f"  禁售类目: {prohibited_count}")
    print(f"  需审批类目: {gated_count}")

    # 写出
    print("\n  写出 Excel...")
    total = len(df)
    with pd.ExcelWriter(args.output, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="完整映射表", index=False)

        # 合规汇总
        summary = [
            {"指标": "版本", "数值": "v12 (合规增强)"},
            {"指标": "生成时间", "数值": time.strftime("%Y-%m-%d %H:%M")},
            {"指标": "总 PT", "数值": total},
            {"指标": "", "数值": ""},
        ]
        for sq, cnt in df["销售资质要求"].value_counts().items():
            summary.append({"指标": f"销售资质-{sq}", "数值": f"{cnt} ({cnt/total:.1%})"})
        summary.append({"指标": "", "数值": ""})
        for ir, cnt in df["IP侵权风险"].value_counts().items():
            summary.append({"指标": f"IP风险-{ir}", "数值": f"{cnt} ({cnt/total:.1%})"})
        summary.append({"指标": "", "数值": ""})
        summary.append({"指标": "LLM 费用", "数值": f"¥{cost:.3f}"})
        pd.DataFrame(summary).to_excel(writer, sheet_name="合规汇总", index=False)

        # 禁售类目清单（关键！）
        prohibited = df[df["销售资质要求"].str.contains("禁售", na=False)]
        if len(prohibited) > 0:
            prohibited[["Walmart Category", "Walmart PTG", "Walmart Product Type",
                          "销售资质要求", "合规说明"]].to_excel(
                writer, sheet_name="⚠️禁售类目", index=False)

        # 需审批类目
        gated = df[df["销售资质要求"].str.contains("审批|受限", na=False)]
        if len(gated) > 0:
            gated[["Walmart Category", "Walmart PTG", "Walmart Product Type",
                     "销售资质要求", "所需认证/文件", "合规说明"]].to_excel(
                writer, sheet_name="需审批类目", index=False)

        # 高 IP 风险清单
        high_ip = df[df["IP侵权风险"] == "高"]
        if len(high_ip) > 0:
            high_ip[["Walmart Category", "Walmart PTG", "Walmart Product Type",
                       "IP侵权风险", "合规说明"]].to_excel(
                writer, sheet_name="高IP风险", index=False)

    print(f"\n✓ v12 保存: {args.output}")
    print(f"\n{'=' * 65}")
    print(f"  v12 合规增强完成")
    print(f"{'=' * 65}")
    print(f"  总 PT:        {total:,}")
    print(f"  禁售:         {prohibited_count:,} ({prohibited_count/total:.1%})")
    print(f"  需审批:       {gated_count:,} ({gated_count/total:.1%})")
    print(f"  高IP风险:     {len(high_ip):,} ({len(high_ip)/total:.1%})")
    print(f"  LLM 费用:     ¥{cost:.3f}")


if __name__ == "__main__":
    main()
