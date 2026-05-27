#!/usr/bin/env python3
"""
组装 Amazon 官方类目树最终产物
================================

输入:
  /tmp/amz_crawl_ckpt.json — 32140 节点爬取结果
  /Users/nextderboy/Downloads/亚马逊数据.csv — 151K 产品 (用于产品热度)

输出:
  ~/Downloads/amazon_taxonomy_official.xlsx:
    - Sheet 1: 类目总览 (L1 + 节点数 + 有样本数)
    - Sheet 2: 完整树 (每行一节点, 含路径/深度/browse_node_id/产品样本数)
    - Sheet 3: 叶子类目 (终端节点, 适合做 Walmart 映射)
    - Sheet 4-N: 按 L1 分拆, 方便定位
  ~/Downloads/amazon_taxonomy_official.json — 嵌套树结构
"""
import json
import pandas as pd
from pathlib import Path
from collections import defaultdict, Counter

CKPT = Path("/tmp/amz_crawl_ckpt.json")
CSV = "/Users/nextderboy/Downloads/亚马逊数据.csv"
OUT_XLSX = Path.home() / "Downloads" / "amazon_taxonomy_official.xlsx"
OUT_JSON = Path.home() / "Downloads" / "amazon_taxonomy_official.json"


# ===================== 1. 加载爬取结果 =====================
print("加载爬取 checkpoint...")
with open(CKPT) as f:
    state = json.load(f)
nodes = state["nodes"]
print(f"  总节点: {len(nodes):,}")

# L1 placeholder 名称清理
L1_NAME_FIX = {
    "L1_amazon-devices": "Amazon Devices & Accessories",
    "L1_amazon-renewed": "Amazon Renewed",
    "L1_appliances": "Appliances",
    "L1_mobile-apps": "Apps & Games",
    "L1_arts-crafts": "Arts, Crafts & Sewing",
    "L1_audible": "Audible Books & Originals",
    "L1_automotive": "Automotive",
    "L1_baby-products": "Baby",
    "L1_beauty": "Beauty & Personal Care",
    "L1_wireless": "Cell Phones & Accessories",
    "L1_fashion": "Clothing, Shoes & Jewelry",
    "L1_coins": "Collectible Coins",
    "L1_pc": "Computers & Accessories",
    "L1_digital-educational-resources": "Digital Educational Resources",
    "L1_dmusic": "Digital Music",
    "L1_electronics": "Electronics",
    "L1_entertainment-collectibles": "Entertainment Collectibles",
    "L1_gift-cards": "Gift Cards",
    "L1_grocery": "Grocery & Gourmet Food",
    "L1_handmade": "Handmade Products",
    "L1_hpc": "Health & Household",
    "L1_home-garden": "Home & Kitchen",
    "L1_industrial": "Industrial & Scientific",
    "L1_digital-text": "Kindle Store",
    "L1_kitchen": "Kitchen & Dining",
    "L1_musical-instruments": "Musical Instruments",
    "L1_office-products": "Office Products",
    "L1_lawn-garden": "Patio, Lawn & Garden",
    "L1_pet-supplies": "Pet Supplies",
    "L1_sports-collectibles": "Sports Collectibles",
    "L1_sporting-goods": "Sports & Outdoors",
    "L1_hi": "Tools & Home Improvement",
    "L1_toys-and-games": "Toys & Games",
    "L1_boost": "Unique Finds",
    "L1_books": "Books",
    "L1_photo": "Camera & Photo",
    "L1_movies-tv": "Movies & TV",
    "L1_music": "CDs & Vinyl",
    "L1_software": "Software",
}

# 修 L1 名称
for nid, n in nodes.items():
    if nid.startswith("L1_"):
        n["name"] = L1_NAME_FIX.get(nid, n["name"])


# ===================== 2. 产品热度 (CSV) =====================
print("加载亚马逊产品数据统计热度...")
# 只读路径列
df_csv = pd.read_csv(CSV, usecols=["类目 ID 链", "类目路径树"],
                      encoding="utf-8-sig")
df_csv = df_csv[df_csv["类目 ID 链"].notna()]
print(f"  有类目链: {len(df_csv):,}")

# 统计: 每个 browse_node_id 在多少产品里出现过
node_product_count = Counter()
for ids in df_csv["类目 ID 链"]:
    for nid in str(ids).split(","):
        nid = nid.strip()
        if nid:
            node_product_count[nid] += 1
print(f"  有样本的 browse_node_id: {len(node_product_count):,}")


# ===================== 3. 构建路径 =====================
# 每个节点: 回溯父节点得到完整路径
def get_path(nid):
    parts = []
    ids = []
    cur = nid
    seen = set()
    while cur and cur in nodes and cur not in seen:
        seen.add(cur)
        parts.append(nodes[cur]["name"])
        ids.append(cur if not cur.startswith("L1_") else "")
        cur = nodes[cur].get("parent_id")
    return list(reversed(parts)), list(reversed(ids))


print("构建路径...")
rows = []
for nid, n in nodes.items():
    path_names, path_ids = get_path(nid)
    path_str = " > ".join(path_names)
    # L1 的 node_id 保留 placeholder 但显示空
    display_id = nid if not nid.startswith("L1_") else ""
    prod_count = node_product_count.get(nid, 0) if display_id else 0
    row = {
        "L1 根类目": path_names[0] if path_names else "",
        "完整路径": path_str,
        "类目名": n["name"],
        "深度": n["depth"],
        "browse_node_id": display_id,
        "父节点ID": n.get("parent_id") or "",
        "产品样本数": prod_count,
        "URL": n["url"],
        "爬取状态": n["status"],
    }
    # 分层展开
    for i, p in enumerate(path_names):
        row[f"L{i+1}"] = p
    rows.append(row)

df_all = pd.DataFrame(rows)
df_all = df_all.sort_values(["L1 根类目", "深度", "完整路径"])
print(f"  共 {len(df_all):,} 行")


# ===================== 4. 判断叶子 =====================
# 叶子 = 没有子节点
children_map = defaultdict(list)
for nid, n in nodes.items():
    p = n.get("parent_id")
    if p:
        children_map[p].append(nid)

leaf_ids = {nid for nid in nodes if not children_map.get(nid)}
print(f"  叶子节点: {len(leaf_ids):,}")

df_all["是否叶子"] = df_all["browse_node_id"].apply(
    lambda x: "是" if x and x in leaf_ids else "")
df_leaf = df_all[df_all["是否叶子"] == "是"].copy()


# ===================== 5. L1 汇总 =====================
l1_summary = []
for l1 in df_all["L1 根类目"].unique():
    if not l1:
        continue
    sub = df_all[df_all["L1 根类目"] == l1]
    leaves = sub[sub["是否叶子"] == "是"]
    with_samples = sub[sub["产品样本数"] > 0]
    l1_summary.append({
        "L1 根类目": l1,
        "总节点数": len(sub),
        "叶子节点数": len(leaves),
        "有产品样本的节点数": len(with_samples),
        "总产品样本数": sub["产品样本数"].sum(),
        "最大深度": sub["深度"].max(),
    })
df_l1 = pd.DataFrame(l1_summary).sort_values("总节点数", ascending=False)


# ===================== 6. 保存 Excel =====================
print(f"\n保存 Excel: {OUT_XLSX}")
with pd.ExcelWriter(OUT_XLSX, engine="openpyxl") as w:
    df_l1.to_excel(w, sheet_name="L1总览", index=False)
    df_leaf.to_excel(w, sheet_name="叶子类目", index=False)
    df_all.to_excel(w, sheet_name="完整树", index=False)

    # 按 L1 分拆
    for l1 in df_l1["L1 根类目"]:
        sub = df_all[df_all["L1 根类目"] == l1].copy()
        # sheet 名限 31 字符
        sn = l1[:28].replace("&", "and").replace("/", "_").replace(",", "")
        try:
            sub.to_excel(w, sheet_name=sn[:31], index=False)
        except Exception as e:
            print(f"    跳过 sheet {sn}: {e}")


# ===================== 7. 保存嵌套 JSON =====================
print(f"保存 JSON: {OUT_JSON}")

def build_tree(nid):
    n = nodes[nid]
    return {
        "name": n["name"],
        "node_id": nid if not nid.startswith("L1_") else None,
        "depth": n["depth"],
        "product_samples": node_product_count.get(nid, 0) if not nid.startswith("L1_") else 0,
        "url": n["url"],
        "children": [build_tree(c) for c in children_map.get(nid, [])],
    }

roots = [nid for nid, n in nodes.items() if n.get("parent_id") is None]
tree = {
    "meta": {
        "total_nodes": len(nodes),
        "total_leaves": len(leaf_ids),
        "l1_count": len(roots),
    },
    "tree": [build_tree(r) for r in roots],
}
with open(OUT_JSON, "w", encoding="utf-8") as f:
    json.dump(tree, f, ensure_ascii=False, indent=2)


# ===================== 8. 汇总打印 =====================
print(f"\n=== Amazon 官方类目树 ===")
print(f"总节点: {len(nodes):,}")
print(f"叶子: {len(leaf_ids):,}")
print(f"有产品样本的节点: {sum(1 for v in node_product_count.values() if v > 0):,}")
print(f"\nL1 总览 (按节点数排序):")
for _, r in df_l1.iterrows():
    print(f"  {r['L1 根类目']:<35} {r['总节点数']:>5} 节点 ({r['叶子节点数']:>4} 叶子) "
          f"{r['总产品样本数']:>8,} 产品样本")
