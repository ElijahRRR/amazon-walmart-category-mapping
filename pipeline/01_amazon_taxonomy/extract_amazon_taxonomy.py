#!/usr/bin/env python3
"""
从亚马逊 CSV 提取完整类目树
===========================

数据源: 151K 产品, 每条有 "类目路径树" (L1 > L2 > ... > 叶子) + "类目 ID 链"
目标: 构建亚马逊完整类目树, 含:
  - 所有独特叶子类目
  - 每一级 L1/L2/L3/.../叶子 的独特值
  - 每个类目对应的 Browse Node ID
  - 每个类目的产品样本数 (热度)

输出:
  1. amazon_taxonomy_tree.xlsx — 多 Sheet
     - 完整类目树: 每行一条路径, 含所有层级 + 叶子 ID + 样本数
     - L1 汇总: 顶级类目 + 子类目数 + 产品数
     - 叶子汇总: 叶子类目 + ID + 样本数
  2. amazon_taxonomy_tree.json — 嵌套树结构, 便于程序读取
"""
import pandas as pd
import json
from collections import defaultdict, Counter

CSV = "/Users/nextderboy/Downloads/亚马逊数据.csv"
OUT_XLSX = "/Users/nextderboy/Downloads/amazon_taxonomy_tree.xlsx"
OUT_JSON = "/Users/nextderboy/Downloads/amazon_taxonomy_tree.json"

print("加载亚马逊数据 (151K 行, 预计 30 秒)...")
df = pd.read_csv(CSV, usecols=["ASIN (商品ID)", "根类目 ID", "类目 ID 链", "类目路径树"],
                 encoding="utf-8-sig")
print(f"  总 ASIN: {len(df):,}")

# 过滤空路径
df = df[df["类目路径树"].notna() & df["类目 ID 链"].notna()]
print(f"  有类目路径的: {len(df):,}")

# === 1. 统计每条完整路径 ===
path_counter = Counter()
path_to_ids = {}   # path -> id_chain
for _, r in df.iterrows():
    path = str(r["类目路径树"]).strip()
    ids = str(r["类目 ID 链"]).strip()
    path_counter[path] += 1
    if path not in path_to_ids:
        path_to_ids[path] = ids

print(f"\n独特完整路径: {len(path_counter):,}")

# === 2. 按层级拆解, 构建父子关系 ===
# 每一级: L1 / L2 / ... / L6
tree = defaultdict(lambda: {"children": defaultdict(int), "sample_count": 0, "ids": set()})

level_names = defaultdict(Counter)  # level -> Counter of names
leaf_counter = Counter()             # 只统计叶子 (最后一级)
leaf_ids = {}                        # leaf name -> browse node id

for path, cnt in path_counter.items():
    parts = [p.strip() for p in path.split(">")]
    ids = path_to_ids[path].split(",")

    # 统计每层名称
    for i, name in enumerate(parts):
        level_names[i+1][name] += cnt

    # 叶子节点
    leaf = parts[-1]
    leaf_counter[leaf] += cnt
    if leaf not in leaf_ids and len(ids) >= len(parts):
        leaf_ids[leaf] = ids[len(parts)-1]

    # 构建嵌套路径 "L1 > L2 > L3"
    for i in range(len(parts)):
        node_path = " > ".join(parts[:i+1])
        tree[node_path]["sample_count"] += cnt
        if i + 1 < len(parts):
            child_path = " > ".join(parts[:i+2])
            tree[node_path]["children"][child_path] += cnt
        # 记录 ID
        if len(ids) > i:
            tree[node_path]["ids"].add(ids[i])

# === 3. 生成 Sheet 1: 完整路径表 ===
rows = []
max_levels = 0
for path, cnt in sorted(path_counter.items(), key=lambda x: -x[1]):
    parts = [p.strip() for p in path.split(">")]
    ids = path_to_ids[path].split(",")
    max_levels = max(max_levels, len(parts))
    row = {"完整路径": path, "叶子类目": parts[-1], "叶子 ID": ids[len(parts)-1] if len(ids) >= len(parts) else "",
           "深度": len(parts), "产品样本数": cnt}
    for i, p in enumerate(parts):
        row[f"L{i+1}"] = p
        row[f"L{i+1}_ID"] = ids[i] if len(ids) > i else ""
    rows.append(row)

df_full = pd.DataFrame(rows)
print(f"完整路径表: {len(df_full)} 行, 最深 {max_levels} 级")

# === 4. 每层独立汇总 ===
level_sheets = {}
for level, counter in sorted(level_names.items()):
    level_df = pd.DataFrame([
        {"层级": f"L{level}", "类目名": name, "产品样本数": cnt}
        for name, cnt in counter.most_common()
    ])
    level_sheets[f"L{level}_类目"] = level_df
    print(f"  L{level}: {len(level_df)} 独特类目")

# === 5. 叶子汇总 ===
leaf_rows = []
for leaf, cnt in leaf_counter.most_common():
    leaf_rows.append({
        "叶子类目名": leaf,
        "Browse Node ID": leaf_ids.get(leaf, ""),
        "产品样本数": cnt,
    })
df_leaf = pd.DataFrame(leaf_rows)
print(f"\n独特叶子类目: {len(df_leaf)}")

# === 6. L1 顶级汇总 (带子类目数) ===
l1_summary = []
for l1_name, l1_cnt in level_names[1].most_common():
    # 该 L1 下独特叶子数
    leaf_count = sum(1 for path in path_counter if path.split(">")[0].strip() == l1_name)
    # 总产品数
    total_prod = sum(cnt for path, cnt in path_counter.items()
                     if path.split(">")[0].strip() == l1_name)
    l1_summary.append({
        "L1 类目": l1_name,
        "独特叶子路径数": leaf_count,
        "总产品样本数": total_prod,
    })
df_l1 = pd.DataFrame(l1_summary)
print(f"\nL1 顶级类目: {len(df_l1)}")

# === 7. 保存 Excel ===
with pd.ExcelWriter(OUT_XLSX, engine="openpyxl") as w:
    df_l1.to_excel(w, sheet_name="L1顶级类目汇总", index=False)
    df_leaf.to_excel(w, sheet_name="叶子类目汇总", index=False)
    df_full.to_excel(w, sheet_name="完整路径表", index=False)
    for name, d in level_sheets.items():
        d.to_excel(w, sheet_name=name, index=False)
print(f"\n✓ Excel: {OUT_XLSX}")

# === 8. 保存 JSON 嵌套树 ===
def build_tree(parent_path, depth=0):
    node = tree.get(parent_path, {})
    children = node.get("children", {})
    result = {
        "name": parent_path.split(" > ")[-1] if parent_path else "ROOT",
        "full_path": parent_path,
        "sample_count": node.get("sample_count", 0),
        "browse_node_ids": list(node.get("ids", set())),
        "children": [build_tree(c, depth+1) for c in children.keys()] if depth < 6 else []
    }
    return result

roots = list(level_names[1].keys())
json_tree = {
    "total_asins": int(df.shape[0]),
    "total_unique_paths": len(path_counter),
    "total_unique_leaves": len(leaf_counter),
    "l1_count": len(roots),
    "l1_roots": [build_tree(r) for r in roots],
}
with open(OUT_JSON, "w", encoding="utf-8") as f:
    json.dump(json_tree, f, ensure_ascii=False, indent=2)
print(f"✓ JSON 树: {OUT_JSON}")

# === 9. 打印摘要 ===
print(f"\n=== 汇总 ===")
print(f"  根 L1 类目数: {len(level_names[1])}")
print(f"  独特 L2: {len(level_names[2])}")
print(f"  独特 L3: {len(level_names[3])}")
print(f"  独特叶子: {len(leaf_counter)}")
print(f"  完整独特路径: {len(path_counter)}")
print(f"\n=== L1 顶级类目 (按产品数排序) ===")
for _, r in df_l1.head(30).iterrows():
    print(f"  {r['L1 类目']:<35} {r['总产品样本数']:>8,} 产品  {r['独特叶子路径数']:>5} 路径")
