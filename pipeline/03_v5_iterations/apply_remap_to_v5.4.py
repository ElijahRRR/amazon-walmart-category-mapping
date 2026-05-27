"""
把 152 行的重映射结果应用到 v5.3 → 生成 v5.4
"""
import os, pandas as pd

V53 = os.path.expanduser('~/Downloads/mapping_detail_v5.3.xlsx')
V54 = os.path.expanduser('~/Downloads/mapping_detail_v5.4.xlsx')
REMAP = '/tmp/audit/pt_diff/remapped_fixed.tsv'

# 读
v = pd.read_excel(V53, sheet_name='映射明细', dtype=str, keep_default_na=False)
remap = pd.read_csv(REMAP, sep='\t', dtype=str, keep_default_na=False)
print(f'v5.3: {len(v)} 行 | 重映射: {len(remap)} 行')

# 用 (叶子+路径+id) 作为匹配 key
def key(df):
    return df['Amazon 叶子'].astype(str)+'|'+df['Amazon 路径'].astype(str)+'|'+df['browse_node_id'].astype(str)
v['_k'] = key(v)
remap['_k'] = key(remap)
remap_d = {r['_k']: r for _, r in remap.iterrows()}

stats = {'更新':0, '未匹配':0}
for i, row in v.iterrows():
    k = row['_k']
    if k not in remap_d:
        continue
    r = remap_d[k]
    v.at[i, 'Walmart Category'] = r['新Walmart Category']
    v.at[i, 'Walmart PTG'] = r['新Walmart PTG']
    v.at[i, 'Walmart Product Type'] = r['新Walmart Product Type']
    v.at[i, '置信度'] = r['置信度']
    v.at[i, '备注'] = f'[沃尔玛类目对齐:{r["重映射原因"]}]'
    v.at[i, '匹配方式'] = 'a2w_agent+walmart_cat_align'
    stats['更新'] += 1
print(f'更新: {stats["更新"]}')

# 重排名
v = v.drop(columns=['_k'])
v = v.sort_values(
    ['Walmart Category','Walmart PTG','Walmart Product Type','Amazon 叶子','browse_node_id'],
    kind='stable'
).reset_index(drop=True)
v['排名'] = v.groupby(['Walmart Category','Walmart PTG','Walmart Product Type'], sort=False).cumcount()+1

# 写
with pd.ExcelWriter(V54, engine='openpyxl') as w:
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

print(f'\n=== v5.4 置信度分布 ===')
print(v['置信度'].value_counts().to_string())
print(f'\n✅ {V54} ({os.path.getsize(V54)/1024:.1f} KB)')
