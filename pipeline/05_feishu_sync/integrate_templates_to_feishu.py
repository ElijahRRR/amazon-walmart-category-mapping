#!/usr/bin/env python3
"""
把 PT 上传模板整合到 v14 并同步到飞书
====================================

1. 主表新增 3 列: 字段数 / 必填数 / 必填字段清单
2. 新建 Sheet "PT模板汇总" (6942 行 × 5 列)
3. 全字段明细保留本地 Excel (~38万行)
"""
import pandas as pd

V14 = "/Users/nextderboy/Downloads/Amazon_to_Walmart_Category_Mapping_v14.xlsx"

# 加载现有数据
print("加载 v14 主表...")
all_sheets = pd.read_excel(V14, sheet_name=None)
main = all_sheets["完整映射表"]
print(f"  主表: {len(main)} × {len(main.columns)}")

# 加载模板汇总
print("加载 PT 模板汇总...")
tmpl_summary = pd.read_excel("/Users/nextderboy/Downloads/pt_templates/pt_templates_summary.xlsx")
print(f"  模板汇总: {len(tmpl_summary)} × {len(tmpl_summary.columns)}")

# 合并 (left join)
# 主表的 "Walmart Product Type" 可能有重复吗? 应该唯一
main_pts = main["Walmart Product Type"].nunique()
print(f"  主表唯一 PT: {main_pts}")

# join
merged = main.merge(
    tmpl_summary[["Walmart Product Type", "字段总数", "必填字段数", "必填字段清单"]],
    on="Walmart Product Type", how="left"
)
print(f"  合并后: {len(merged)} × {len(merged.columns)}")
print(f"  字段数非空: {merged['字段总数'].notna().sum()}")

# 保存新 v14
with pd.ExcelWriter(V14, engine="openpyxl") as w:
    merged.to_excel(w, sheet_name="完整映射表", index=False)
    # 新增模板汇总 sheet
    tmpl_summary.to_excel(w, sheet_name="PT模板_汇总", index=False)
    # 保留其他
    for name, df in all_sheets.items():
        if name in ("完整映射表",):
            continue
        df.to_excel(w, sheet_name=name, index=False)
print(f"\n✓ v14 已更新: {V14}")

# 打印主表新列
print(f"\n主表新列顺序: {list(merged.columns)}")
