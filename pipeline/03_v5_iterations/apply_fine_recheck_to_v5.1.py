"""
将精细复检结果合并回 v5.1，生成 v5.2。

输入:
  - ~/Downloads/mapping_detail_v5.1.xlsx
  - /tmp/audit/a2w/recheck_fine/output/*_recheck.tsv (17个精细复检结果)

处理:
  - 复检结论=保留 → 原样保留
  - 复检结论=修正 → 更新 Walmart Cat/PTG/PT
  - 复检结论=降级至中 → 置信度改为"中"
  - 复检结论=降级至低 → 置信度改为"低"
  - 复检结论=降级无对应 → 全置为"-", "无对应Walmart PT", "无"

输出: ~/Downloads/mapping_detail_v5.2.xlsx
"""
import os, glob, csv, pandas as pd

V51 = os.path.expanduser('~/Downloads/mapping_detail_v5.1.xlsx')
V52 = os.path.expanduser('~/Downloads/mapping_detail_v5.2.xlsx')
RECHECK_DIR = '/tmp/audit/a2w/recheck_fine/output'


def read_tsv(path):
    rows = []
    with open(path) as f:
        r = csv.reader(f, delimiter='\t')
        header = next(r)
        n = len(header)
        for row in r:
            if len(row) < n:
                row = row + [''] * (n - len(row))
            elif len(row) > n:
                row = row[:n-1] + ['\t'.join(row[n-1:])]
            rows.append(row)
    return pd.DataFrame(rows, columns=header)


def main():
    # 1. 读所有精细复检结果
    dfs = []
    for f in sorted(glob.glob(os.path.join(RECHECK_DIR, '*_recheck.tsv'))):
        dfs.append(read_tsv(f))
    rc = pd.concat(dfs, ignore_index=True)
    print(f'读入精细复检: {len(rc)} 行')

    # 2. 读 v5.1
    v = pd.read_excel(V51, sheet_name='映射明细', dtype=str, keep_default_na=False)
    print(f'读入 v5.1: {len(v)} 行')

    # 3. 建索引
    def key(df):
        return df['Amazon 叶子'].astype(str) + '|' + df['Amazon 路径'].astype(str) + '|' + df['browse_node_id'].astype(str)
    v['_key'] = key(v)
    rc['_key'] = key(rc)
    rc_d = {r['_key']: r for _, r in rc.iterrows()}

    # 4. 应用
    stats = {'保留':0, '修正':0, '降级至中':0, '降级至低':0, '降级无对应':0, '未匹配':0}
    for i, row in v.iterrows():
        k = row['_key']
        if k not in rc_d:
            continue
        r = rc_d[k]
        verdict = r['复检结论'].strip()
        note = r['复检备注'].strip()

        if verdict == '保留':
            stats['保留'] += 1
        elif verdict == '修正':
            v.at[i, 'Walmart Category'] = r['Walmart Category']
            v.at[i, 'Walmart PTG'] = r['Walmart PTG']
            v.at[i, 'Walmart Product Type'] = r['Walmart Product Type']
            v.at[i, '备注'] = f'[精细复检修正:{note}]'
            v.at[i, '匹配方式'] = 'a2w_agent+fine_recheck'
            stats['修正'] += 1
        elif verdict == '降级至中':
            v.at[i, '置信度'] = '中'
            v.at[i, '备注'] = (row['备注'] + f' [精细复检:{note}]').strip()
            stats['降级至中'] += 1
        elif verdict == '降级至低':
            v.at[i, '置信度'] = '低'
            v.at[i, '备注'] = (row['备注'] + f' [精细复检:{note}]').strip()
            stats['降级至低'] += 1
        elif verdict == '降级无对应':
            v.at[i, 'Walmart Category'] = '-'
            v.at[i, 'Walmart PTG'] = '-'
            v.at[i, 'Walmart Product Type'] = '无对应Walmart PT'
            v.at[i, '置信度'] = '无'
            v.at[i, '备注'] = f'[精细复检降级:{note}]'
            v.at[i, '匹配方式'] = 'a2w_agent+fine_recheck'
            stats['降级无对应'] += 1

    print(f'\n=== 应用统计 ===')
    for k, x in stats.items():
        print(f'  {k}: {x}')

    # 5. 重排名
    v = v.drop(columns=['_key'])
    v = v.sort_values(
        ['Walmart Category','Walmart PTG','Walmart Product Type','Amazon 叶子','browse_node_id'],
        kind='stable').reset_index(drop=True)
    v['排名'] = v.groupby(['Walmart Category','Walmart PTG','Walmart Product Type'], sort=False).cumcount() + 1

    # 6. 统计
    print(f'\n=== v5.2 置信度分布 ===')
    print(v['置信度'].value_counts().to_string())

    # 7. 写
    with pd.ExcelWriter(V52, engine='openpyxl') as w:
        v.to_excel(w, sheet_name='映射明细', index=False)
        summary = v.groupby(['Walmart Category'], as_index=False).agg(
            PT数=('Walmart Product Type','nunique'),
            Amazon叶子数=('Amazon 叶子','count'),
            高置信度=('置信度', lambda s: (s=='高').sum()),
            中置信度=('置信度', lambda s: (s=='中').sum()),
            低置信度=('置信度', lambda s: (s=='低').sum()),
            无对应=('置信度', lambda s: (s=='无').sum()),
        )
        summary.to_excel(w, sheet_name='按Category汇总', index=False)
    print(f'\n✅ v5.2 已导出: {V52}')
    print(f'   文件大小: {os.path.getsize(V52)/1024:.1f} KB')


if __name__ == '__main__':
    main()
