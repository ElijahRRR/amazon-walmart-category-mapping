"""
合并所有 A→W 代理的输出 TSV → 生成 v5 映射表。

v5 结构（与 v4 保持一致）：
- Sheet "映射明细": 每个 Amazon 叶子一行，按 Walmart PT 聚合并排序
- 列: Walmart Category | Walmart PTG | Walmart Product Type | Amazon 叶子 |
       Amazon 路径 | browse_node_id | 排名 | 置信度 | 匹配方式 | 备注

输入：/tmp/audit/a2w/final_map/{name}_final.tsv (40 个主文件，跳过 _a/_b/_patch 子文件)
输出：~/Downloads/mapping_detail_v5.xlsx
"""

import os
import glob
import re
from pathlib import Path
import pandas as pd


FINAL_MAP_DIR = '/tmp/audit/a2w/final_map'
OUTPUT_PATH = os.path.expanduser('~/Downloads/mapping_detail_v5.xlsx')

# 排除拆分/patch 子文件
EXCLUDE_SUFFIX_PATTERN = re.compile(r'_(a|b|patch|part\d+[ab]?)_final\.tsv$')


def collect_tsvs():
    """找到所有主 _final.tsv 文件（排除 _a/_b/_patch 子文件）。"""
    all_files = sorted(glob.glob(os.path.join(FINAL_MAP_DIR, '*_final.tsv')))
    main_files = []
    for f in all_files:
        name = os.path.basename(f)
        # 排除规则：*_a_final.tsv, *_b_final.tsv, *_patch_final.tsv
        if name.endswith('_a_final.tsv') or name.endswith('_b_final.tsv') \
           or name.endswith('_patch_final.tsv'):
            continue
        # 再排除 Grocery_and_Gourmet_Food_part2a_final.tsv / part2b_final.tsv 类
        stem = name.replace('_final.tsv', '')
        if stem.endswith('a') or stem.endswith('b'):
            # 看前一字符是否是数字：这种是 _part2a / _part2b 的模式
            prev = stem[-2:-1] if len(stem) >= 2 else ''
            if prev.isdigit():
                continue
        main_files.append(f)
    return main_files


CONFIDENCE_VALUES = {'高', '中', '低', '无'}


def normalize_row(row, n):
    """将每行规范成 n 列：用置信度锚定列位。

    预期 8 列: 0=叶子, 1=路径, 2=id, 3=Cat, 4=PTG, 5=PT, 6=置信度, 7=备注
    """
    if len(row) == n:
        return row

    # 找置信度锚点（高/中/低/无）
    conf_idx = None
    for i, v in enumerate(row):
        if v in CONFIDENCE_VALUES:
            conf_idx = i
    if conf_idx is None:
        # 找不到锚点，按长度对齐：超长合并末列、短缺尾部补空
        if len(row) > n:
            return row[: n - 1] + ['\t'.join(row[n - 1 :])]
        return row + [''] * (n - len(row))

    # 以置信度为锚点: 前 0..6 位应为叶子/路径/id/Cat/PTG/PT/置信度，备注是 conf_idx 之后的全部
    # 已知: 前 3 列 (叶子/路径/id) 总是存在
    head3 = row[:3]
    # Cat, PTG, PT 占位 = conf_idx - 3 个
    mid_cnt = conf_idx - 3
    mid = row[3:conf_idx]
    # 如果 mid 不足 3 个，在中间补 '-'（表示无对应）
    if mid_cnt < 3:
        mid = mid + ['-'] * (3 - mid_cnt)
    # 如果 mid 超过 3 个（重复的"无对应Walmart PT"），取最后 3 个
    elif mid_cnt > 3:
        mid = mid[-3:]
    conf = row[conf_idx]
    tail = row[conf_idx + 1:]
    remark = '\t'.join(tail) if tail else ''

    return head3 + mid + [conf, remark]


def read_tsv(path):
    """读取单个 TSV 并清洗。用置信度列做锚点修正列错位。"""
    import csv
    rows = []
    with open(path, encoding='utf-8') as f:
        reader = csv.reader(f, delimiter='\t')
        header = next(reader)
        n = len(header)
        for row in reader:
            rows.append(normalize_row(row, n))
    df = pd.DataFrame(rows, columns=header, dtype=str)
    src = os.path.basename(path).replace('_final.tsv', '')
    df['来源批次'] = src
    return df


def main():
    files = collect_tsvs()
    print(f'发现 {len(files)} 个主 TSV 文件:')
    for f in files:
        print(f'  - {os.path.basename(f)}')

    # 合并
    dfs = [read_tsv(f) for f in files]
    full = pd.concat(dfs, ignore_index=True)
    print(f'\n合并后总行数: {len(full)}')

    # 列名规范化：与 v4 对齐
    # 输入列: Amazon 叶子 | Amazon 路径 | browse_node_id | Walmart Category | Walmart PTG | Walmart PT | 置信度 | 备注 | 来源批次
    # v4 列:  Walmart Category | Walmart PTG | Walmart Product Type | Amazon 叶子 | Amazon 路径 | browse_node_id | 排名 | 置信度 | 匹配方式 | 备注
    full = full.rename(columns={'Walmart PT': 'Walmart Product Type'})

    # 过滤掉没有映射的（Walmart PT = "无对应Walmart PT"）→ 保留还是丢弃？
    # v4 里应该没这类条目；v5 保留它们但标记清楚（反正置信度="无"）
    # 这里先统计一下
    no_match = (full['Walmart Product Type'] == '无对应Walmart PT').sum()
    print(f'无对应 Walmart PT 的叶子数: {no_match}')

    # 修正"无对应Walmart PT"行但置信度为空的情况 → 统一设为"无"
    mask = (full['Walmart Product Type'] == '无对应Walmart PT') & (full['置信度'] == '')
    full.loc[mask, '置信度'] = '无'
    print(f'修正空置信度行数: {mask.sum()}')

    # 修正 "无对应Walmart PT" 写到 Walmart Category 列的错位情况
    mask2 = (full['Walmart Category'] == '无对应Walmart PT') & (full['Walmart Product Type'] == '')
    full.loc[mask2, 'Walmart Category'] = '-'
    full.loc[mask2, 'Walmart PTG'] = '-'
    full.loc[mask2, 'Walmart Product Type'] = '无对应Walmart PT'
    print(f'修正 PT 列错位行数: {mask2.sum()}')

    # 统一：PT="无对应Walmart PT" 的所有行
    no_pt = full['Walmart Product Type'] == '无对应Walmart PT'
    # Category/PTG 若不是 "-" 一律归一化
    need_dash_cat = no_pt & (full['Walmart Category'] != '-')
    full.loc[need_dash_cat, 'Walmart Category'] = '-'
    need_dash_ptg = no_pt & (full['Walmart PTG'] != '-')
    full.loc[need_dash_ptg, 'Walmart PTG'] = '-'
    print(f'归一化 Category="-" 行数: {need_dash_cat.sum()}')
    print(f'归一化 PTG="-" 行数: {need_dash_ptg.sum()}')

    # 置信度：PT="无对应" 但置信度 != "无" → 统一改为 "无"
    wrong_conf = no_pt & (full['置信度'] != '无')
    full.loc[wrong_conf, '置信度'] = '无'
    print(f'归一化 置信度="无" 行数: {wrong_conf.sum()}')

    # 加"匹配方式"列（a2w 映射都是 agent 自动判定，暂标 "a2w_agent"）
    full['匹配方式'] = 'a2w_agent'

    # 按 (Walmart Category, Walmart PTG, Walmart Product Type) 排序后加"排名"
    # 排名在同一 PT 内从 1 开始
    full = full.sort_values(
        by=['Walmart Category', 'Walmart PTG', 'Walmart Product Type',
            'Amazon 叶子', 'browse_node_id'],
        kind='stable',
    ).reset_index(drop=True)
    full['排名'] = (
        full.groupby(
            ['Walmart Category', 'Walmart PTG', 'Walmart Product Type'],
            sort=False,
        )
        .cumcount()
        + 1
    )

    # 最终列顺序
    out_cols = [
        'Walmart Category', 'Walmart PTG', 'Walmart Product Type',
        'Amazon 叶子', 'Amazon 路径', 'browse_node_id',
        '排名', '置信度', '匹配方式', '备注', '来源批次',
    ]
    out = full[out_cols].copy()

    # 统计
    unique_pts = out[out['Walmart Product Type'] != '无对应Walmart PT'][
        ['Walmart Category', 'Walmart PTG', 'Walmart Product Type']
    ].drop_duplicates()
    print(f'\n=== 统计 ===')
    print(f'总行数: {len(out)}')
    print(f'覆盖 Walmart PT 数: {len(unique_pts)}')
    print(f'按置信度分布:')
    print(out['置信度'].value_counts().to_string())

    # 写 Excel
    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    with pd.ExcelWriter(OUTPUT_PATH, engine='openpyxl') as writer:
        out.to_excel(writer, sheet_name='映射明细', index=False)

        # 统计汇总 sheet
        summary = out.groupby(
            ['Walmart Category'], as_index=False
        ).agg(
            PT数=('Walmart Product Type', 'nunique'),
            Amazon叶子数=('Amazon 叶子', 'count'),
            高置信度=('置信度', lambda s: (s == '高').sum()),
            中置信度=('置信度', lambda s: (s == '中').sum()),
            低置信度=('置信度', lambda s: (s == '低').sum()),
            无对应=('置信度', lambda s: (s == '无').sum()),
        )
        summary.to_excel(writer, sheet_name='按Category汇总', index=False)

    print(f'\n✅ v5 已导出: {OUTPUT_PATH}')
    print(f'   文件大小: {os.path.getsize(OUTPUT_PATH) / 1024:.1f} KB')


if __name__ == '__main__':
    main()
