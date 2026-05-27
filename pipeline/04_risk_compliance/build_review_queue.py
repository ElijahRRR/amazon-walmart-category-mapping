#!/usr/bin/env python3
"""
生成"待人工复核"清单
========================

两类可疑条目:
  1. LLM 纠正了高频数据 (最高频 BSR >= 70% 却被推翻) — 可能 LLM 错
  2. 禁售判定缺乏明确关键词 — 可能过度判定禁售
"""
import pandas as pd
import re

V13 = "/Users/nextderboy/Downloads/Amazon_to_Walmart_Category_Mapping_v13.xlsx"

df = pd.read_excel(V13, sheet_name="完整映射表")

# 类型 1: 可疑 LLM 纠正
suspicious_corrections = []
# 全部"真实_LLM重审纠正" (96 条) - LLM 两轮都要改的，仍需人工确认
for _, r in df[df["映射来源"] == "真实_LLM重审纠正"].iterrows():
    bsr = str(r.get("BSR分布", ""))
    m = re.search(r"\((\d+)条,(\d+)%\)", bsr)
    top_count, top_pct = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
    suspicious_corrections.append({
        "复核类型": "A. LLM两轮都纠正 (需人工确认)",
        "优先级": "高" if top_pct >= 70 else "中" if top_pct >= 50 else "低",
        "Walmart Category": r.get("Walmart Category", ""),
        "Walmart PT": r["Walmart Product Type"],
        "当前映射": r.get("推荐Amazon BSR类目", ""),
        "原最高频BSR": bsr.split("|")[0].strip() if "|" in bsr else bsr[:80],
        "最高频占比": f"{top_pct}%" if top_pct else "",
        "样本数": top_count,
        "LLM 理由": str(r.get("LLM理由", ""))[:200],
        "建议": f"LLM 两轮都选了纠正。如 BSR最高频占比{top_pct}%高且怀疑被过度纠正，改回最高频",
    })

# 类型 2: 可疑禁售
HIGH_RISK_KW = [
    "firearm", "gun", "weapon", "ammunition", "knife", "blade",
    "sex", "adult", "erotic", "bondage", "fetish", "dildo", "sexual",
    "alcohol", "beer", "wine", "liquor", "spirit", "whisky",
    "tobacco", "vape", "cigarette", "cigar", "nicotine", "e-liquid",
    "drug", "cbd", "thc", "hemp", "marijuana", "cannabis",
    "pesticide", "fertilizer", "insecticide",
    "infant formula", "baby formula",
    "explosive", "fireworks", "grenade",
]
suspicious_prohibited = []
for _, r in df[df["政策状态"] == "禁售"].iterrows():
    pt_lower = r["Walmart Product Type"].lower()
    compliance = str(r.get("合规说明", ""))
    # 跳过: 关键词明确 OR 已经过 C 类二次复核 (LLM 重审确认禁售)
    if any(k in pt_lower for k in HIGH_RISK_KW):
        continue
    if "[二次复核: 确认禁售]" in compliance:
        continue
    suspicious_prohibited.append({
            "复核类型": "B. 禁售可能过激",
            "优先级": "高",
            "Walmart Category": r.get("Walmart Category", ""),
            "Walmart PT": r["Walmart Product Type"],
            "当前映射": r.get("推荐Amazon BSR类目", ""),
            "原最高频BSR": "",
            "最高频占比": "",
            "样本数": "",
            "LLM 理由": str(r.get("合规说明", ""))[:300],
            "建议": "核查 Walmart 官方政策: 该 PT 是否真禁售? 若为误判, 改回'附条件'或'需审批'",
        })

# 类型 3: 单条映射错误(手动识别的几条)
manual_errors = [
    {
        "复核类型": "C. 映射明显错误",
        "优先级": "高",
        "Walmart Category": "Beauty",
        "Walmart PT": "Hair Dryers",
        "当前映射": "Adapters & Multi-Outlets",
        "原最高频BSR": "",
        "最高频占比": "",
        "样本数": "",
        "LLM 理由": "被错误映射到'电源适配器'而非'美容吹风机'",
        "建议": "应映射到 Beauty & Personal Care > Hair Care > Hair Styling Tools > Hair Dryers",
    },
]

all_review = suspicious_corrections + suspicious_prohibited + manual_errors
review_df = pd.DataFrame(all_review)

# 排序: 优先级 → 类型
review_df["_sort"] = review_df["优先级"].map({"高": 0, "中": 1, "低": 2})
review_df = review_df.sort_values(["_sort", "复核类型"]).drop(columns="_sort")

print(f"总复核条目: {len(review_df)}")
print("\n分布:")
print(review_df["复核类型"].value_counts())
print("\n优先级:")
print(review_df["优先级"].value_counts())

# 保存到 v13
all_sheets = pd.read_excel(V13, sheet_name=None)
with pd.ExcelWriter(V13, engine="openpyxl") as w:
    for name, d in all_sheets.items():
        if name == "待人工复核":
            continue  # 跳过旧版，用新 review_df 覆盖
        d.to_excel(w, sheet_name=name, index=False)
    review_df.to_excel(w, sheet_name="待人工复核", index=False)

print(f"\n✓ 已写入 v13 的'待人工复核' Sheet")

# 另外输出 CSV 便于团队下载
review_df.to_csv("/Users/nextderboy/Downloads/待人工复核清单.csv",
                   index=False, encoding="utf-8-sig")
print(f"✓ CSV: /Users/nextderboy/Downloads/待人工复核清单.csv")
