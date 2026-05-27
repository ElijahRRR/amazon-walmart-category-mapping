"""
合并 26 批审核结果，应用到 v5.4 生成 v5.5
"""
import os, glob, csv, pandas as pd

V54 = os.path.expanduser('~/Downloads/mapping_detail_v5.4.xlsx')
V55 = os.path.expanduser('~/Downloads/mapping_detail_v5.5.xlsx')
AUDIT_DIR = '/tmp/audit/recheck_v54/output'


def read_tsv(path):
    rows=[]
    with open(path) as f:
        r=csv.reader(f, delimiter='\t')
        header=next(r)
        n=len(header)
        for row in r:
            if len(row) < n:
                row = row + ['']*(n-len(row))
            elif len(row) > n:
                row = row[:n-1] + ['\t'.join(row[n-1:])]
            rows.append(row)
    return pd.DataFrame(rows, columns=header)


# 读所有审核
dfs=[]
for f in sorted(glob.glob(os.path.join(AUDIT_DIR, '*_audit.tsv'))):
    df = read_tsv(f)
    df['_source'] = os.path.basename(f).replace('_audit.tsv','')
    dfs.append(df)
audit = pd.concat(dfs, ignore_index=True)
print(f'读入审核: {len(audit)} 行')
print(f'\n审核结论分布:')
print(audit['审核结论'].value_counts().to_string())

# 读 v5.4
v = pd.read_excel(V54, sheet_name='映射明细', dtype=str, keep_default_na=False)
print(f'\nv5.4: {len(v)} 行')

# 索引（仅用 叶子+browse_node_id，因部分代理改写了路径）
def key(df):
    return df['Amazon 叶子'].astype(str)+'|'+df['browse_node_id'].astype(str)
v['_k'] = key(v)
audit['_k'] = key(audit)
audit_d = {r['_k']: r for _, r in audit.iterrows()}

stats = {'升高':0,'保留中':0,'降低':0,'修正':0,'降级无对应':0,'未匹配':0}
for i, row in v.iterrows():
    k = row['_k']
    if k not in audit_d:
        continue
    r = audit_d[k]
    verdict = str(r['审核结论']).strip()
    note = str(r['审核备注']).strip()

    if verdict == '升高':
        v.at[i, '置信度'] = '高'
        v.at[i, '备注'] = (str(row['备注']) + f' [审核升高:{note}]').strip()
        stats['升高'] += 1
    elif verdict == '保留中':
        # 不变
        stats['保留中'] += 1
    elif verdict == '降低':
        v.at[i, '置信度'] = '低'
        v.at[i, '备注'] = (str(row['备注']) + f' [审核降低:{note}]').strip()
        stats['降低'] += 1
    elif verdict == '修正':
        v.at[i, 'Walmart Category'] = r['Walmart Category']
        v.at[i, 'Walmart PTG'] = r['Walmart PTG']
        v.at[i, 'Walmart Product Type'] = r['Walmart Product Type']
        # 沿用 audit 给的置信度（如果没给则保留中）
        if r['置信度'] in ('高','中','低','无'):
            v.at[i, '置信度'] = r['置信度']
        v.at[i, '备注'] = f'[审核修正:{note}]'
        v.at[i, '匹配方式'] = 'a2w_agent+v5.5_audit'
        stats['修正'] += 1
    elif verdict == '降级无对应':
        v.at[i, 'Walmart Category'] = '-'
        v.at[i, 'Walmart PTG'] = '-'
        v.at[i, 'Walmart Product Type'] = '无对应Walmart PT'
        v.at[i, '置信度'] = '无'
        v.at[i, '备注'] = f'[审核降级:{note}]'
        v.at[i, '匹配方式'] = 'a2w_agent+v5.5_audit'
        stats['降级无对应'] += 1

print(f'\n=== 应用统计 ===')
for k, x in stats.items():
    print(f'  {k}: {x}')

# 重排名
v = v.drop(columns=['_k'])
v = v.sort_values(['Walmart Category','Walmart PTG','Walmart Product Type','Amazon 叶子','browse_node_id'], kind='stable').reset_index(drop=True)
v['排名'] = v.groupby(['Walmart Category','Walmart PTG','Walmart Product Type'], sort=False).cumcount()+1

print(f'\n=== v5.5 置信度分布 ===')
print(v['置信度'].value_counts().to_string())

# 写
with pd.ExcelWriter(V55, engine='openpyxl') as w:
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
print(f'\n✅ {V55} ({os.path.getsize(V55)/1024:.1f} KB)')
