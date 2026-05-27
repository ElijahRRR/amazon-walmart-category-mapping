#!/usr/bin/env python3
"""
Amazon → Walmart 类目映射表 v8 自动生成脚本
============================================

用法:
    python3 generate_mapping_v8.py \
        --wm ~/Downloads/walmart_all_stores_YYYYMMDD_HHMM.xlsx \
        --amz ~/Downloads/亚马逊数据.csv \
        --v3 ~/Downloads/Amazon_to_Walmart_Category_Mapping_v3.xlsx \
        --output ~/Downloads/Amazon_to_Walmart_Category_Mapping_v8.xlsx

三阶段匹配:
  A. 真实数据匹配 — Walmart ASIN × Amazon ASIN 交叉，按频率推荐
  B. 域内 BSR 推断 — v3 同 L1 域内，PT 名称与 BSR 叶子相似度匹配
  C. v3 兜底 — 无匹配数据时保留 v3 映射
"""

import argparse
import re
import warnings
from difflib import SequenceMatcher
from pathlib import Path

import pandas as pd

warnings.filterwarnings("ignore")

SCRIPT_DIR = Path(__file__).parent
PT_MAPPING_PATH = SCRIPT_DIR / "walmart_official_specs" / "PT_Mapping.xlsx"


# ═══════════════════════════════════════════════════════════════════
#  工具函数
# ═══════════════════════════════════════════════════════════════════

def parse_bsr(raw):
    """从 BSR 原始文本提取最末叶子类目名"""
    if pd.isna(raw):
        return None
    matches = re.findall(r"#[\d,]+\s+in\s*([^#$\n]+)", str(raw))
    return matches[-1].strip().rstrip(".") if matches else None


def get_path_segment(path, n):
    """从类目路径树取第 n 级（0-indexed）"""
    if pd.isna(path):
        return None
    parts = str(path).split(">")
    return parts[n].strip() if len(parts) > n else None


def similarity(a, b):
    """两个字符串的相似度 (0~1)"""
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a.lower(), b.lower()).ratio()


# ═══════════════════════════════════════════════════════════════════
#  Step 1: 加载 Walmart PT 完整层级
# ═══════════════════════════════════════════════════════════════════

def load_pt_hierarchy():
    """从 PT_Mapping.xlsx 读取 Category / PTG / PT 三级层级"""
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
    return hierarchy


# ═══════════════════════════════════════════════════════════════════
#  Step 2: 加载 v3 映射 + 合规列
# ═══════════════════════════════════════════════════════════════════

def load_v3(v3_path):
    """加载 v3 映射表，返回 {PT: row_dict}"""
    df = pd.read_excel(v3_path, sheet_name=0)
    v3_map = {}
    for _, row in df.iterrows():
        pt = str(row.get("Walmart Product Type", "")).strip()
        if not pt:
            continue
        v3_map[pt] = {
            "amazon_l1": str(row.get("Amazon Level 1 (Top Category)", "")).strip(),
            "amazon_l2": str(row.get("Amazon Level 2", "")).strip(),
            "amazon_l3": str(row.get("Amazon Level 3", "")).strip(),
            "v3_notes": str(row.get("Notes", "")) if pd.notna(row.get("Notes")) else "",
            "销售资质要求": str(row.get("销售资质要求", "")) if pd.notna(row.get("销售资质要求")) else "",
            "所需认证/文件": str(row.get("所需认证/文件", "")) if pd.notna(row.get("所需认证/文件")) else "",
            "IP侵权风险": str(row.get("IP侵权风险", "")) if pd.notna(row.get("IP侵权风险")) else "",
            "合规说明": str(row.get("合规说明", "")) if pd.notna(row.get("合规说明")) else "",
        }
    return v3_map


# ═══════════════════════════════════════════════════════════════════
#  Step 3: 构建真实数据索引
# ═══════════════════════════════════════════════════════════════════

def build_real_data_index(wm_path, amz_path):
    """
    从 Walmart 产品 × Amazon 采集数据交叉匹配，
    返回 per-PT 的聚合统计。
    """
    print("加载 Walmart 产品数据...")
    wm = pd.read_excel(wm_path, sheet_name="全部商品")
    # 兼容多种列名: 新版 "sku", 旧版 "SKU(ASIN)", 合并版 "asin"
    if "asin" in wm.columns:
        asin_col = "asin"
    elif "sku" in wm.columns:
        asin_col = "sku"
    else:
        asin_col = "SKU(ASIN)"
    wm = wm[[asin_col, "productType"]].dropna()
    wm = wm.rename(columns={asin_col: "asin"})
    wm["asin"] = wm["asin"].astype(str).str.strip()
    wm = wm[wm["productType"] != "default"]
    wm = wm.drop_duplicates("asin")
    print(f"  Walmart 有效 ASIN: {len(wm)}")

    print("加载 Amazon 采集数据...")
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
    amz["path_l1"] = amz["category_path"].apply(lambda x: get_path_segment(x, 0))
    amz["path_l2"] = amz["category_path"].apply(lambda x: get_path_segment(x, 1))
    amz["path_l3"] = amz["category_path"].apply(
        lambda x: get_path_segment(x, 2) if pd.notna(x) and len(str(x).split(">")) > 2 else get_path_segment(x, 1)
    )
    print(f"  Amazon 总 ASIN: {len(amz)}")

    print("ASIN 交叉匹配...")
    merged = amz.merge(wm, on="asin", how="inner")
    print(f"  匹配成功: {len(merged)} 条")
    print(f"  覆盖 PT 数: {merged['productType'].nunique()}")

    # 按 PT 聚合统计
    pt_stats = {}
    for pt, grp in merged.groupby("productType"):
        n = len(grp)

        # BSR 叶子分布
        bsr_vc = grp["bsr_leaf"].dropna().value_counts()
        bsr_dist = [(cat, int(cnt)) for cat, cnt in bsr_vc.items()]

        # 路径叶子分布
        leaf_vc = grp["path_leaf"].dropna().value_counts()

        # L1 / L2 / L3 最高频
        l1_top = grp["path_l1"].dropna().value_counts().index[0] if grp["path_l1"].notna().any() else ""
        l2_top = grp["path_l2"].dropna().value_counts().index[0] if grp["path_l2"].notna().any() else ""
        l3_top = grp["path_l3"].dropna().value_counts().index[0] if grp["path_l3"].notna().any() else ""

        # 最高频 BSR 占比
        top_bsr_cat = bsr_vc.index[0] if len(bsr_vc) > 0 else ""
        top_bsr_pct = float(bsr_vc.iloc[0] / n) if len(bsr_vc) > 0 else 0.0

        # 推荐 Amazon 路径（频率明细）
        path_detail = "|".join(
            f"{cat}({cnt}条,{cnt/n:.0%})" for cat, cnt in bsr_dist[:5]
        ) if bsr_dist else ""

        # 置信度
        if top_bsr_pct >= 0.8 and n >= 10:
            conf = "高"
        elif top_bsr_pct >= 0.6 and n >= 5:
            conf = "中"
        elif n >= 3:
            conf = "低"
        else:
            conf = "待验证"

        pt_stats[pt] = {
            "sample_count": n,
            "top_bsr": top_bsr_cat,
            "top_bsr_pct": top_bsr_pct,
            "path_detail": path_detail,
            "amazon_l1": l1_top,
            "amazon_l2": l2_top,
            "amazon_l3": l3_top,
            "confidence": conf,
            "source": "真实数据",
        }

    # 构建 BSR 索引（供阶段 B 使用）: bsr_leaf → set of L1 domains
    bsr_to_l1 = {}
    for _, row in merged.dropna(subset=["bsr_leaf", "path_l1"]).iterrows():
        bsr = row["bsr_leaf"]
        l1 = row["path_l1"]
        bsr_to_l1.setdefault(l1, set()).add(bsr)

    return pt_stats, bsr_to_l1


# ═══════════════════════════════════════════════════════════════════
#  Step 4: 域内 BSR 推断
# ═══════════════════════════════════════════════════════════════════

def infer_domain_bsr(pt_name, v3_l1, bsr_to_l1):
    """
    在 v3 指定的 Amazon L1 域内，找与 PT 名称最相似的 BSR 叶子。
    返回 (best_bsr, score) 或 (None, 0)。
    """
    candidates = bsr_to_l1.get(v3_l1, set())
    if not candidates:
        return None, 0.0

    best_bsr = None
    best_score = 0.0

    pt_lower = pt_name.lower()
    for bsr in candidates:
        # 计算相似度：组合 SequenceMatcher + 包含奖励
        score = similarity(pt_name, bsr)
        bsr_lower = bsr.lower()
        # 包含匹配加分
        if pt_lower in bsr_lower or bsr_lower in pt_lower:
            score = max(score, 0.7)
        # 单词重叠加分
        pt_words = set(re.findall(r"\w+", pt_lower))
        bsr_words = set(re.findall(r"\w+", bsr_lower))
        overlap = pt_words & bsr_words
        if overlap and len(overlap) / max(len(pt_words), 1) >= 0.5:
            score = max(score, 0.55)

        if score > best_score:
            best_score = score
            best_bsr = bsr

    return best_bsr, best_score


# ═══════════════════════════════════════════════════════════════════
#  Step 5: 生成完整映射表
# ═══════════════════════════════════════════════════════════════════

def generate_mapping(pt_stats, bsr_to_l1, hierarchy, v3_map):
    """生成 6942 行完整映射表"""
    rows = []
    all_pts = set(hierarchy.keys()) | set(v3_map.keys())
    print(f"\n生成映射表，共 {len(all_pts)} 个 PT...")

    counters = {"真实数据": 0, "域内BSR推断": 0, "v3推测": 0}

    for pt in sorted(all_pts):
        hier = hierarchy.get(pt, {"category": "", "ptg": ""})
        v3 = v3_map.get(pt, {})

        if pt in pt_stats:
            # ── 阶段 A: 真实数据 ──
            s = pt_stats[pt]
            counters["真实数据"] += 1
            rows.append({
                "Walmart Category": hier["category"],
                "Walmart PTG (Product Type Group)": hier["ptg"],
                "Walmart Product Type": pt,
                "推荐Amazon L1": s["amazon_l1"],
                "推荐Amazon L2": s["amazon_l2"],
                "推荐Amazon L3": s["amazon_l3"],
                "推荐Amazon BSR类目": s["top_bsr"],
                "推荐Amazon路径": s["path_detail"],
                "样本数": s["sample_count"],
                "最高频BSR占比": f'{s["top_bsr_pct"]:.1%}',
                "映射置信度": s["confidence"],
                "映射来源": "真实数据",
                "v3在该L3下的竞争PT数": "",
                "备注": "",
                "销售资质要求": v3.get("销售资质要求", ""),
                "所需认证/文件": v3.get("所需认证/文件", ""),
                "IP侵权风险": v3.get("IP侵权风险", ""),
                "合规说明": v3.get("合规说明", ""),
            })
        else:
            # ── 阶段 B: 域内推断 ──
            v3_l1 = v3.get("amazon_l1", "")
            best_bsr, score = infer_domain_bsr(pt, v3_l1, bsr_to_l1)

            if best_bsr and score >= 0.3:
                # 域内置信度
                if score >= 0.7:
                    conf = "域内高"
                elif score >= 0.4:
                    conf = "域内中"
                else:
                    conf = "域内低"

                n_candidates = len(bsr_to_l1.get(v3_l1, set()))
                counters["域内BSR推断"] += 1
                rows.append({
                    "Walmart Category": hier["category"],
                    "Walmart PTG (Product Type Group)": hier["ptg"],
                    "Walmart Product Type": pt,
                    "推荐Amazon L1": v3_l1,
                    "推荐Amazon L2": v3.get("amazon_l2", ""),
                    "推荐Amazon L3": v3.get("amazon_l3", ""),
                    "推荐Amazon BSR类目": f"{best_bsr}({score:.2f},L1域,{n_candidates}个候选)",
                    "推荐Amazon路径": "",
                    "样本数": 0,
                    "最高频BSR占比": "",
                    "映射置信度": conf,
                    "映射来源": "域内BSR推断",
                    "v3在该L3下的竞争PT数": "",
                    "备注": "",
                    "销售资质要求": v3.get("销售资质要求", ""),
                    "所需认证/文件": v3.get("所需认证/文件", ""),
                    "IP侵权风险": v3.get("IP侵权风险", ""),
                    "合规说明": v3.get("合规说明", ""),
                })
            else:
                # ── 阶段 C: v3 兜底 ──
                counters["v3推测"] += 1
                rows.append({
                    "Walmart Category": hier["category"],
                    "Walmart PTG (Product Type Group)": hier["ptg"],
                    "Walmart Product Type": pt,
                    "推荐Amazon L1": v3.get("amazon_l1", ""),
                    "推荐Amazon L2": v3.get("amazon_l2", ""),
                    "推荐Amazon L3": v3.get("amazon_l3", ""),
                    "推荐Amazon BSR类目": "",
                    "推荐Amazon路径": "",
                    "样本数": 0,
                    "最高频BSR占比": "",
                    "映射置信度": "v3保留",
                    "映射来源": "v3推测",
                    "v3在该L3下的竞争PT数": "",
                    "备注": v3.get("v3_notes", ""),
                    "销售资质要求": v3.get("销售资质要求", ""),
                    "所需认证/文件": v3.get("所需认证/文件", ""),
                    "IP侵权风险": v3.get("IP侵权风险", ""),
                    "合规说明": v3.get("合规说明", ""),
                })

    for src, cnt in counters.items():
        print(f"  {src}: {cnt} 条")

    return pd.DataFrame(rows)


# ═══════════════════════════════════════════════════════════════════
#  Step 6: 写出 Excel（4 个 Sheet）
# ═══════════════════════════════════════════════════════════════════

def write_excel(df, output_path):
    """生成带 4 个 Sheet 的最终 Excel"""
    total = len(df)

    with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
        # ── Sheet 1: 完整映射表 ──
        df.to_excel(writer, sheet_name="完整映射表", index=False)

        # ── Sheet 2: 置信度汇总 ──
        summary_rows = [
            {"指标": "总 Walmart Product Type 数", "数值": total},
            {"指标": "真实数据覆盖 PT", "数值": len(df[df["映射来源"] == "真实数据"])},
            {"指标": "域内BSR推断 PT", "数值": len(df[df["映射来源"] == "域内BSR推断"])},
            {"指标": "v3推测保留 PT", "数值": len(df[df["映射来源"] == "v3推测"])},
            {"指标": "真实数据覆盖率", "数值": f'{len(df[df["映射来源"] == "真实数据"]) / total:.1%}'},
            {"指标": "", "数值": ""},
        ]
        # 置信度分布
        conf_vc = df["映射置信度"].value_counts()
        for conf, cnt in conf_vc.items():
            summary_rows.append({"指标": f"置信度 - {conf}", "数值": f"{cnt} ({cnt/total:.1%})"})

        pd.DataFrame(summary_rows).to_excel(writer, sheet_name="置信度汇总", index=False)

        # ── Sheet 3: 高中置信度速查 ──
        quick = df[df["映射置信度"].isin(["高", "中"])].copy()
        quick = quick[["Walmart Category", "Walmart Product Type",
                        "推荐Amazon BSR类目", "映射置信度", "样本数", "最高频BSR占比"]]
        quick.to_excel(writer, sheet_name="高中置信度速查", index=False)

        # ── Sheet 4: 按类目汇总 ──
        cat_stats = []
        for cat, grp in df.groupby("Walmart Category"):
            if not cat:
                continue
            real = grp[grp["映射来源"] == "真实数据"]
            cat_stats.append({
                "Walmart Category": cat,
                "PT总数": len(grp),
                "真实数据PT": len(real),
                "高置信": len(grp[grp["映射置信度"] == "高"]),
                "中置信": len(grp[grp["映射置信度"] == "中"]),
                "v3保留": len(grp[grp["映射置信度"] == "v3保留"]),
                "真实覆盖率": f'{len(real) / len(grp):.1%}' if len(grp) > 0 else "0%",
            })
        cat_df = pd.DataFrame(cat_stats).sort_values("PT总数", ascending=False)
        cat_df.to_excel(writer, sheet_name="按类目汇总", index=False)

    print(f"\n✓ 已保存: {output_path}")
    print(f"  Sheet 1: 完整映射表 ({total} 行)")
    print(f"  Sheet 2: 置信度汇总")
    print(f"  Sheet 3: 高中置信度速查 ({len(quick)} 行)")
    print(f"  Sheet 4: 按类目汇总 ({len(cat_df)} 个类目)")


# ═══════════════════════════════════════════════════════════════════
#  main
# ═══════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(description="Amazon→Walmart 类目映射表 v8 生成器")
    parser.add_argument("--wm", required=True, help="Walmart 产品 Excel 路径")
    parser.add_argument("--amz", required=True, help="Amazon 采集 CSV 路径")
    parser.add_argument("--v3", required=True, help="v3 映射表 Excel 路径")
    parser.add_argument("--output", default=None, help="输出 Excel 路径")
    args = parser.parse_args()

    if args.output is None:
        args.output = str(Path.home() / "Downloads" / "Amazon_to_Walmart_Category_Mapping_v8.xlsx")

    print("=" * 60)
    print("  Amazon → Walmart 类目映射表 v8 生成器")
    print("=" * 60)
    print(f"  Walmart 数据: {args.wm}")
    print(f"  Amazon 数据:  {args.amz}")
    print(f"  v3 映射表:    {args.v3}")
    print(f"  输出文件:     {args.output}")
    print("=" * 60)

    hierarchy = load_pt_hierarchy()
    print(f"PT 层级: {len(hierarchy)} 个")

    v3_map = load_v3(args.v3)
    print(f"v3 映射: {len(v3_map)} 个 PT")

    pt_stats, bsr_to_l1 = build_real_data_index(args.wm, args.amz)

    df = generate_mapping(pt_stats, bsr_to_l1, hierarchy, v3_map)
    write_excel(df, args.output)

    # 与 v7 对比
    print("\n── 与 v7 对比 ──")
    print(f"  v7 真实数据: 3,767 (54.3%)")
    v8_real = len(df[df["映射来源"] == "真实数据"])
    print(f"  v8 真实数据: {v8_real:,} ({v8_real/len(df):.1%})")
    v8_v3 = len(df[df["映射来源"] == "v3推测"])
    print(f"  v7 v3保留:   2,568 (37.0%)")
    print(f"  v8 v3保留:   {v8_v3:,} ({v8_v3/len(df):.1%})")


if __name__ == "__main__":
    main()
