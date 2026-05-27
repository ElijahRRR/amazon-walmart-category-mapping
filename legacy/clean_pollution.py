#!/usr/bin/env python3
"""
清理映射明细里的非实物 L1 污染行
================================

非实物 L1 (这些 Amazon 类目不是卖家可上架的实物商品):
  Kindle Store / Audible Books / Books
  Amazon Renewed
  Movies & TV / CDs & Vinyl / Digital Music
  Apps & Games / Software
  Digital Educational Resources

对于被清除后候选不足 5 的 PT:
  - 清理过的空位不补 (留给用户手动补, 或下轮 LLM 重跑)
  - 保持剩余排名顺序 (不重排, 原排名 1-5 里删掉的就是缺)

输出:
  1. 更新本地 mapping_detail_v3.xlsx
  2. 重写飞书 映射明细 (行数变化, 必须整表覆盖)
"""
import pandas as pd
import json, re, subprocess, time

DETAIL = "/Users/nextderboy/Downloads/mapping_detail_v2.xlsx"
DETAIL_V3 = "/Users/nextderboy/Downloads/mapping_detail_v3.xlsx"
TOKEN = "Gx9HsYEO6hA7cMtK28acVuzonwc"
SHEET = "2p5sL6"

POLLUTED_L1 = {
    "Kindle Store", "Audible Books & Originals", "Books",
    "Amazon Renewed",
    "Movies & TV", "CDs & Vinyl", "Digital Music",
    "Apps & Games", "Software",
    "Digital Educational Resources",
}

print("加载 v2...")
df = pd.read_excel(DETAIL, sheet_name="映射明细")
print(f"  原: {len(df)} 行")

def get_l1(path):
    if pd.isna(path): return ""
    return str(path).split(" > ")[0].strip()

df["_l1"] = df["Amazon 路径"].apply(get_l1)
polluted_mask = df["_l1"].isin(POLLUTED_L1)
print(f"  待删污染: {polluted_mask.sum()}")

# 过滤
df_clean = df[~polluted_mask].drop(columns=["_l1"]).reset_index(drop=True)

# 重排序 (保持原顺序)
df_clean = df_clean.sort_values(["Walmart Category", "Walmart PTG",
                                   "Walmart Product Type", "排名"])
print(f"  清理后: {len(df_clean)} 行")

with pd.ExcelWriter(DETAIL_V3, engine="openpyxl") as w:
    df_clean.to_excel(w, sheet_name="映射明细", index=False)
print(f"✓ {DETAIL_V3}")


# ========== 同步飞书 (整表覆盖 + 清尾行) ==========
print("\n同步飞书...")
values = df_clean.fillna("").values.tolist()
for row in values:
    for i, v in enumerate(row):
        if isinstance(v, float) and str(v) == "nan":
            row[i] = ""
    # browse_node_id 转字符串, 排名转 int
    if len(row) >= 6:
        row[5] = str(row[5])
    if len(row) >= 7:
        try:
            row[6] = int(row[6])
        except:
            pass

# 写列头
subprocess.run([
    "lark-cli", "api", "PUT",
    f"/open-apis/sheets/v2/spreadsheets/{TOKEN}/values",
    "--as", "bot",
    "--data", json.dumps({"valueRange": {"range": f"{SHEET}!A1:J1",
                                          "values": [list(df_clean.columns)]}},
                         ensure_ascii=False)
], capture_output=True, text=True)

n = len(values)
BATCH = 300
batches = (n + BATCH - 1) // BATCH
for bi in range(batches):
    s, e = bi * BATCH, min((bi + 1) * BATCH, n)
    rng = f"{SHEET}!A{s+2}:J{e+1}"
    data = json.dumps({"valueRange": {"range": rng, "values": values[s:e]}},
                      ensure_ascii=False)
    r = subprocess.run([
        "lark-cli", "api", "PUT",
        f"/open-apis/sheets/v2/spreadsheets/{TOKEN}/values",
        "--as", "bot", "--data", data,
    ], capture_output=True, text=True)
    ok = re.search(r'"code"\s*:\s*0', r.stdout)
    if bi % 10 == 0 or not ok:
        print(f"  批 {bi+1}/{batches} {'✓' if ok else '❌'}")
    if not ok:
        print(f"    {r.stdout[:300]}")
        break
    time.sleep(0.1)

# 清空多余尾行 (原 28397 行 → 新 28089 行, 剩 308 行的 A:J 要清空)
# 原尾行 = 28397+1 = 28398
# 新尾行 = 28089+1 = 28090
# 需清空 28091-28398 共 308 行
print(f"\n清空尾部多余的 {28397-len(df_clean)} 行...")
empty_rng = f"{SHEET}!A{len(df_clean)+2}:J28398"
subprocess.run([
    "lark-cli", "api", "PUT",
    f"/open-apis/sheets/v2/spreadsheets/{TOKEN}/values",
    "--as", "bot",
    "--data", json.dumps({"valueRange": {"range": empty_rng,
                                          "values": [[""] * 10 for _ in range(28397-len(df_clean))]}},
                         ensure_ascii=False)
], capture_output=True, text=True)
print("✓ 清理完成")
