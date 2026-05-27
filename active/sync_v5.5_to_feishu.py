#!/usr/bin/env python3
"""
同步 mapping_detail_v5.5.xlsx 到飞书"映射明细" Sheet
=====================================================
- 目标: Gx9HsYEO6hA7cMtK28acVuzonwc / sheet 2p5sL6 (映射明细)
- v5.2: 15770 行 / 11 列 (A-K)
- v4 原有: 8920 行 × 20 列

策略：
1. 写表头 A1:K1（11 列）
2. 分批 PUT 数据 A2:K15771
3. 清空 L-T 列（原 v4 以外的残留）: L1:T{max(old,new)}
4. 清空尾部多余行（如果老版本行数 > 新版本）

依赖: lark-cli (配置在 /Users/nextderboy/.claude/CLAUDE.md)
"""
import pandas as pd
import json
import re
import subprocess
import time

V55 = "/Users/nextderboy/Downloads/mapping_detail_v5.5.xlsx"
TOKEN = "Gx9HsYEO6hA7cMtK28acVuzonwc"
SHEET = "2p5sL6"  # 映射明细

OLD_ROW_COUNT = 15771  # 旧数据行数（含表头）
OLD_COL_COUNT = 20    # 旧列数

print(f"加载 {V55} ...")
df = pd.read_excel(V55, sheet_name="映射明细").fillna("")

# browse_node_id → str, 排名 → int
df["browse_node_id"] = df["browse_node_id"].astype(str).str.replace(".0", "", regex=False)
df["排名"] = pd.to_numeric(df["排名"], errors="coerce").fillna(1).astype(int)

COLS = list(df.columns)
NCOL = len(COLS)
NROW = len(df)
LAST_COL = chr(ord("A") + NCOL - 1)  # K
print(f"  {NROW} 行 × {NCOL} 列 (A-{LAST_COL})")
print(f"  列: {COLS}")


def lark_put(rng, values, retries=2):
    data = json.dumps(
        {"valueRange": {"range": rng, "values": values}},
        ensure_ascii=False,
    )
    for attempt in range(retries + 1):
        r = subprocess.run(
            [
                "lark-cli", "api", "PUT",
                f"/open-apis/sheets/v2/spreadsheets/{TOKEN}/values",
                "--as", "bot", "--data", data,
            ],
            capture_output=True,
            text=True,
        )
        if re.search(r'"code"\s*:\s*0', r.stdout):
            return r, True
        if attempt < retries:
            time.sleep(1.0 * (attempt + 1))
    return r, False


# ============================================================
# 0. 扩容 Sheet 行数到 NROW+1
# ============================================================
NEED_ROWS = NROW + 1  # 含表头
if OLD_ROW_COUNT < NEED_ROWS:
    add = NEED_ROWS - OLD_ROW_COUNT
    print(f"\n[0] 扩容 Sheet (+{add} 行)...")
    data = json.dumps({
        "dimension": {
            "sheetId": SHEET,
            "majorDimension": "ROWS",
            "length": add,
        },
    }, ensure_ascii=False)
    r = subprocess.run(
        [
            "lark-cli", "api", "POST",
            f"/open-apis/sheets/v2/spreadsheets/{TOKEN}/dimension_range",
            "--as", "bot", "--data", data,
        ],
        capture_output=True,
        text=True,
    )
    ok = re.search(r'"code"\s*:\s*0', r.stdout)
    print(f"  {'✓' if ok else '❌'} {r.stdout[:200]}")
    if not ok:
        print("扩容失败,尝试继续（可能 PUT 会自动扩容）")


# ============================================================
# 1. 写表头
# ============================================================
print("\n[1] 写表头 A1:{LAST}1...".format(LAST=LAST_COL))
r, ok = lark_put(f"{SHEET}!A1:{LAST_COL}1", [COLS])
print(f"  {'✓' if ok else '❌'}")
if not ok:
    print(r.stdout[:400])


# ============================================================
# 2. 分批写数据
# ============================================================
print(f"\n[2] 分批写 {NROW} 行数据...")
values = df.values.tolist()
for row in values:
    for i, v in enumerate(row):
        if isinstance(v, float) and str(v) == "nan":
            row[i] = ""
        elif COLS[i] == "排名":
            try:
                row[i] = int(v)
            except Exception:
                row[i] = 1
        else:
            row[i] = str(v) if v != "" else ""

BATCH = 300
batches = (NROW + BATCH - 1) // BATCH
fail = 0
for bi in range(batches):
    s, e = bi * BATCH, min((bi + 1) * BATCH, NROW)
    rng = f"{SHEET}!A{s + 2}:{LAST_COL}{e + 1}"
    r, ok = lark_put(rng, values[s:e])
    if bi % 10 == 0 or not ok or bi == batches - 1:
        print(f"  批 {bi + 1}/{batches} 行[{s + 2}-{e + 1}] {'✓' if ok else '❌'}")
    if not ok:
        fail += 1
        print(f"    {r.stdout[:300]}")
        if fail >= 3:
            print("连续失败 3 次, 中止")
            break
    else:
        fail = 0
    time.sleep(0.12)


# ============================================================
# 3. 清空 L-T 列（老 v4 遗留的额外列）
# ============================================================
print(f"\n[3] 清空 L-T 列 (old 列 11-20)...")
EXTRA_COL_START = chr(ord("A") + NCOL)  # L
EXTRA_COL_END = chr(ord("A") + OLD_COL_COUNT - 1)  # T
max_row_to_clear = max(OLD_ROW_COUNT, NROW + 1)
if NCOL < OLD_COL_COUNT:
    CHUNK = 500
    cleared = 0
    while cleared < max_row_to_clear:
        s = cleared + 1
        e = min(cleared + CHUNK, max_row_to_clear)
        rng = f"{SHEET}!{EXTRA_COL_START}{s}:{EXTRA_COL_END}{e}"
        cols_to_clear = OLD_COL_COUNT - NCOL
        empty = [[""] * cols_to_clear for _ in range(e - s + 1)]
        r, ok = lark_put(rng, empty)
        print(f"  清 {rng} {'✓' if ok else '❌'}")
        if not ok:
            print(f"    {r.stdout[:200]}")
            break
        cleared = e
        time.sleep(0.15)


# ============================================================
# 4. 清空尾部多余行（如果新行数 < 老行数）
# ============================================================
# 实际情况: 8920 < 15771，所以这步不需要做

print("\n✅ v5.2 同步完成")
print(f"   表格 URL: https://my.feishu.cn/sheets/{TOKEN}?sheet={SHEET}")
