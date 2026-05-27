"""
将复检结果合并回 v5，生成 v5.1 (mapping_detail_v5.1.xlsx)。

输入:
  - ~/Downloads/mapping_detail_v5.xlsx (原始v5)
  - /tmp/audit/a2w/recheck/output/*_recheck.tsv (26个复检结果)

处理:
  - 按 (Amazon 叶子 + 路径 + browse_node_id) 作为匹配键
  - 复检结论=保留 → 若提供新置信度则升级，否则原样
  - 复检结论=修正 → 更新 Walmart Category/PTG/PT/置信度
  - 复检结论=降级无对应 → 设为 '-', '-', '无对应Walmart PT', '无'
  - 备注字段追加"[复检]" + 复检备注

输出:
  ~/Downloads/mapping_detail_v5.1.xlsx
"""

import os
import glob
import csv
import pandas as pd

V5_PATH = os.path.expanduser('~/Downloads/mapping_detail_v5.xlsx')
RECHECK_DIR = '/tmp/audit/a2w/recheck/output'
V51_PATH = os.path.expanduser('~/Downloads/mapping_detail_v5.1.xlsx')


def read_recheck_tsv(path):
    rows = []
    with open(path, encoding='utf-8') as f:
        reader = csv.reader(f, delimiter='\t')
        header = next(reader)
        for row in reader:
            # 容忍字段数差异：10列或9列
            if len(row) < 10:
                row = row + [''] * (10 - len(row))
            elif len(row) > 10:
                row = row[:9] + ['\t'.join(row[9:])]
            rows.append(row)
    return pd.DataFrame(rows, columns=header[:10] if len(header) >= 10 else header + [''] * (10 - len(header)))


def main():
    # 1. 读所有复检结果
    all_recheck = []
    for f in sorted(glob.glob(os.path.join(RECHECK_DIR, '*_recheck.tsv'))):
        df = read_recheck_tsv(f)
        df['_source_batch'] = os.path.basename(f).replace('_recheck.tsv', '')
        all_recheck.append(df)
    rc = pd.concat(all_recheck, ignore_index=True)
    print(f'读入复检结果: {len(rc)} 行')

    # 2. 读原始 v5
    v5 = pd.read_excel(V5_PATH, sheet_name='映射明细', dtype=str, keep_default_na=False)
    print(f'读入 v5: {len(v5)} 行')

    # 3. 建匹配键
    def make_key(df):
        return df['Amazon 叶子'].astype(str) + '|' + df['Amazon 路径'].astype(str) + '|' + df['browse_node_id'].astype(str)

    v5['_key'] = make_key(v5)
    rc['_key'] = make_key(rc)
    rc_dict = {row['_key']: row for _, row in rc.iterrows()}

    # 4. 应用复检
    stats = {'保留': 0, '保留_升级高': 0, '修正': 0, '降级无对应': 0, '未匹配': 0}
    for i, row in v5.iterrows():
        if row['置信度'] != '中':
            continue
        k = row['_key']
        if k not in rc_dict:
            stats['未匹配'] += 1
            continue
        r = rc_dict[k]
        verdict = r['复检结论'].strip()
        note = r['复检备注'].strip()

        if verdict == '保留':
            # 若复检输出置信度 ≠ 原"中"，应用（如"高"）
            new_conf = r['置信度'].strip()
            if new_conf and new_conf != '中' and new_conf in ('高', '中', '低'):
                v5.at[i, '置信度'] = new_conf
                if new_conf == '高':
                    stats['保留_升级高'] += 1
                else:
                    stats['保留'] += 1
            else:
                stats['保留'] += 1
            if note:
                v5.at[i, '备注'] = (v5.at[i, '备注'] + f' [复检:{note}]').strip()

        elif verdict == '修正':
            v5.at[i, 'Walmart Category'] = r['Walmart Category']
            v5.at[i, 'Walmart PTG'] = r['Walmart PTG']
            v5.at[i, 'Walmart Product Type'] = r['Walmart Product Type']
            new_conf = r['置信度'].strip()
            if new_conf in ('高', '中', '低', '无'):
                v5.at[i, '置信度'] = new_conf
            v5.at[i, '备注'] = f'[复检修正:{note}]'
            v5.at[i, '匹配方式'] = 'a2w_agent+recheck'
            stats['修正'] += 1

        elif verdict == '降级无对应':
            v5.at[i, 'Walmart Category'] = '-'
            v5.at[i, 'Walmart PTG'] = '-'
            v5.at[i, 'Walmart Product Type'] = '无对应Walmart PT'
            v5.at[i, '置信度'] = '无'
            v5.at[i, '备注'] = f'[复检降级:{note}]'
            v5.at[i, '匹配方式'] = 'a2w_agent+recheck'
            stats['降级无对应'] += 1

    print(f'\n=== 复检应用统计 ===')
    for k, v in stats.items():
        print(f'  {k}: {v}')

    # 5. 重新计算排名（因为部分 Walmart PT 变了）
    v5 = v5.drop(columns=['_key'])
    v5 = v5.sort_values(
        ['Walmart Category', 'Walmart PTG', 'Walmart Product Type', 'Amazon 叶子', 'browse_node_id'],
        kind='stable',
    ).reset_index(drop=True)
    v5['排名'] = (
        v5.groupby(['Walmart Category', 'Walmart PTG', 'Walmart Product Type'], sort=False)
        .cumcount() + 1
    )

    # 6. 统计
    print(f'\n=== v5.1 最终置信度分布 ===')
    print(v5['置信度'].value_counts().to_string())

    # 7. 写 Excel
    with pd.ExcelWriter(V51_PATH, engine='openpyxl') as writer:
        v5.to_excel(writer, sheet_name='映射明细', index=False)
        summary = v5.groupby(['Walmart Category'], as_index=False).agg(
            PT数=('Walmart Product Type', 'nunique'),
            Amazon叶子数=('Amazon 叶子', 'count'),
            高置信度=('置信度', lambda s: (s == '高').sum()),
            中置信度=('置信度', lambda s: (s == '中').sum()),
            低置信度=('置信度', lambda s: (s == '低').sum()),
            无对应=('置信度', lambda s: (s == '无').sum()),
        )
        summary.to_excel(writer, sheet_name='按Category汇总', index=False)

    print(f'\n✅ v5.1 已导出: {V51_PATH}')
    print(f'   文件大小: {os.path.getsize(V51_PATH) / 1024:.1f} KB')


if __name__ == '__main__':
    main()
