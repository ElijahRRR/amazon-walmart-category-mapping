#!/usr/bin/env python3
"""
准备 A→W 代理的输入
=====================
1. 把 15770 个 Amazon 叶子切分成 32 个代理
2. 为每个代理生成:
   - 待映射叶子 TSV
   - 相关 Walmart Category 的 PT 列表 (作为供选答案)
   - v4 中该 L1 已存在的映射 (作为参考, 防止代理重复判断)
"""
import pandas as pd
import glob, os

A1 = "/tmp/audit/amazon_l1"
OUT = "/tmp/audit/a2w"
V4 = "/Users/nextderboy/Downloads/mapping_detail_v4.xlsx"

# Amazon L1 → Walmart Category 关联表
# 主: 代理优先挑这个 Category 的 PT
# 次: 也允许跨到这些 Category (边界情况)
L1_TO_CAT = {
    "Automotive":                   ("Vehicles", ["Home Improvement", "Sporting Goods"]),
    "Industrial_and_Scientific":    ("Business & Industrial", ["Home Improvement", "Electronics", "Office"]),
    "Clothing_Shoes_and_Jewelry":   ("Fashion", ["Baby", "Sporting Goods"]),
    "Sports_and_Outdoors":          ("Sporting Goods", ["Toys", "Garden & Patio", "Health & Personal Care"]),
    "Grocery_and_Gourmet_Food":     ("Food & Beverage", ["Animals"]),
    "Tools_and_Home_Improvement":   ("Home Improvement", ["Garden & Patio", "Safety & Emergency", "Business & Industrial"]),
    "Home_and_Kitchen":             ("Home", ["Furniture", "Occasion & Seasonal", "Arts & Crafts"]),
    "Health_and_Household":         ("Health & Personal Care", ["Household", "Safety & Emergency", "Beauty"]),
    "Patio_Lawn_and_Garden":        ("Garden & Patio", ["Animals", "Sporting Goods", "Home Improvement"]),
    "Toys_and_Games":               ("Toys", ["Occasion & Seasonal", "Sporting Goods", "Baby"]),
    "Pet_Supplies":                 ("Animals", []),
    "Arts_Crafts_and_Sewing":       ("Arts & Crafts", ["Office", "Occasion & Seasonal"]),
    "Beauty_and_Personal_Care":     ("Beauty", ["Health & Personal Care"]),
    "Office_Products":              ("Office", ["Arts & Crafts", "Electronics"]),
    "Electronics":                  ("Electronics", ["Photography", "Musical Instruments"]),
    "Baby":                         ("Baby", ["Fashion", "Toys"]),
    "Cell_Phones_and_Accessories":  ("Electronics", []),
    "Kitchen_and_Dining":           ("Home", ["Food & Beverage"]),
    "Amazon_Devices_and_Accessories": ("Electronics", []),
    "Sports_Collectibles":          ("Sporting Goods", ["Everything Else"]),
    "Computers_and_Accessories":    ("Electronics", ["Office"]),
    "Entertainment_Collectibles":   ("Everything Else", ["Toys"]),
    "Camera_and_Photo":             ("Photography", ["Electronics"]),
    "Handmade_Products":            ("Arts & Crafts", ["Fashion", "Home"]),
    "Collectible_Coins":            ("Everything Else", []),
}

TARGET = 600
SMALL_THRESHOLD = 200

# 载入 v4 作为已有映射参考
print("加载 v4 作为参考...")
v4 = pd.read_excel(V4, sheet_name="映射明细").fillna("")
v4["browse_node_id"] = v4["browse_node_id"].astype(str).str.replace(".0", "", regex=False)
# 按 Amazon 路径的 L1 分组
def get_amz_l1(path):
    if not path or pd.isna(path): return ""
    return str(path).split(" > ")[0].strip()
v4["_amz_l1"] = v4["Amazon 路径"].apply(get_amz_l1)
v4_real = v4[(v4["Amazon 叶子"] != "PT无合适映射") & (v4["Amazon 叶子"] != "") & v4["Amazon 叶子"].notna()]
print(f"  v4 有效映射行: {len(v4_real)}")

# 构建路径→PT 的 lookup (路径比 node_id 更可靠, 跨数据源)
v4_path_lookup = {}
for _, r in v4_real.iterrows():
    path = str(r["Amazon 路径"]).strip()
    if path and path not in v4_path_lookup:
        v4_path_lookup[path] = (r["Walmart Category"], r["Walmart PTG"],
                                r["Walmart Product Type"], r["置信度"])
print(f"  路径→PT 查找表: {len(v4_path_lookup)} 条")

# Amazon L1 显示名 → 文件名 映射 (路径里叶子 L1 可能和文件名不同)
L1_DISPLAY = {
    "Automotive": "Automotive",
    "Industrial_and_Scientific": "Industrial & Scientific",
    "Clothing_Shoes_and_Jewelry": "Clothing, Shoes & Jewelry",
    "Sports_and_Outdoors": "Sports & Outdoors",
    "Grocery_and_Gourmet_Food": "Grocery & Gourmet Food",
    "Tools_and_Home_Improvement": "Tools & Home Improvement",
    "Home_and_Kitchen": "Home & Kitchen",
    "Health_and_Household": "Health & Household",
    "Patio_Lawn_and_Garden": "Patio, Lawn & Garden",
    "Toys_and_Games": "Toys & Games",
    "Pet_Supplies": "Pet Supplies",
    "Arts_Crafts_and_Sewing": "Arts, Crafts & Sewing",
    "Beauty_and_Personal_Care": "Beauty & Personal Care",
    "Office_Products": "Office Products",
    "Electronics": "Electronics",
    "Baby": "Baby",
    "Cell_Phones_and_Accessories": "Cell Phones & Accessories",
    "Kitchen_and_Dining": "Kitchen & Dining",
    "Amazon_Devices_and_Accessories": "Amazon Devices & Accessories",
    "Sports_Collectibles": "Sports Collectibles",
    "Computers_and_Accessories": "Computers & Accessories",
    "Entertainment_Collectibles": "Entertainment Collectibles",
    "Camera_and_Photo": "Camera & Photo",
    "Handmade_Products": "Handmade Products",
    "Collectible_Coins": "Collectible Coins",
}

# 从 walmart_overview.md 构建 Category → PTG → PT 结构 (通过 v4 里的 PT)
cat_ptg_pt = {}  # cat → {ptg: [pt list]}
for _, r in v4.iterrows():
    c, p, t = r["Walmart Category"], r["Walmart PTG"], r["Walmart Product Type"]
    if not c or not p or not t:
        continue
    cat_ptg_pt.setdefault(c, {}).setdefault(p, set()).add(t)

# 全部 Walmart PT (用于 small bucket)
all_pts_rows = []
for c, ptgs in cat_ptg_pt.items():
    for p, pts in ptgs.items():
        for t in sorted(pts):
            all_pts_rows.append((c, p, t))
print(f"Walmart 总 PT 数: {len(set(t for _,_,t in all_pts_rows))}")

# 生成 walmart_context 文件: 按 Category 分
for cat, ptgs in cat_ptg_pt.items():
    rows = [("Walmart Category", "Walmart PTG", "Walmart Product Type")]
    for p, pts in sorted(ptgs.items()):
        for t in sorted(pts):
            rows.append((cat, p, t))
    safe_name = cat.replace(" & ", "_and_").replace(" ", "_")
    with open(f"{OUT}/walmart_context/{safe_name}_pts.tsv", "w") as f:
        for r in rows:
            f.write("\t".join(r) + "\n")
print(f"walmart_context/ 生成 {len(cat_ptg_pt)} 个 Category 的 PT 列表")

# 处理每个 Amazon L1: 切分并生成代理输入
agents_manifest = []
for l1_file in sorted(glob.glob(f"{A1}/*.tsv")):
    l1_name = os.path.basename(l1_file).replace(".tsv", "")
    if l1_name not in L1_TO_CAT:
        print(f"⚠️ {l1_name} 无 Category 关联, 归 small_bucket")
        continue
    main_cat, aux_cats = L1_TO_CAT[l1_name]
    leaves = pd.read_csv(l1_file, sep="\t", dtype=str).fillna("")
    # 标准化列名: nid/path → browse_node_id/Amazon 路径
    leaves = leaves.rename(columns={"nid": "browse_node_id", "path": "Amazon 路径",
                                     "name": "Amazon 叶子"})
    n = len(leaves)
    display_l1 = L1_DISPLAY[l1_name]

    # 判断切片数
    if n >= TARGET:
        n_parts = -(-n // TARGET)
    else:
        n_parts = 1

    per = -(-n // n_parts)
    for part_i in range(n_parts):
        lo = part_i * per
        hi = min(n, (part_i + 1) * per)
        sub = leaves.iloc[lo:hi].copy()
        # 附加 "已有映射" 3 列
        sub["已有_Walmart_Category"] = ""
        sub["已有_Walmart_PTG"] = ""
        sub["已有_Walmart_PT"] = ""
        for i, r in sub.iterrows():
            path = str(r.get("Amazon 路径", "")).strip()
            if path in v4_path_lookup:
                c, p, t, _ = v4_path_lookup[path]
                sub.at[i, "已有_Walmart_Category"] = c
                sub.at[i, "已有_Walmart_PTG"] = p
                sub.at[i, "已有_Walmart_PT"] = t

        part_name = f"{l1_name}_part{part_i+1}" if n_parts > 1 else l1_name
        sub.to_csv(f"{OUT}/agent_input/{part_name}.tsv", sep="\t", index=False)
        covered = (sub["已有_Walmart_PT"] != "").sum()
        agents_manifest.append({
            "name": part_name,
            "leaves": int(len(sub)),
            "covered_by_v4": int(covered),
            "main_cat": main_cat,
            "aux_cats": aux_cats,
        })
        print(f"  {part_name}: {len(sub)} 叶子, v4 已覆盖 {covered}, 主={main_cat}")

# 保存 manifest
import json
with open(f"{OUT}/agents_manifest.json", "w") as f:
    json.dump(agents_manifest, f, indent=2, ensure_ascii=False)
print(f"\n共 {len(agents_manifest)} 个代理任务")
print(f"manifest: {OUT}/agents_manifest.json")
