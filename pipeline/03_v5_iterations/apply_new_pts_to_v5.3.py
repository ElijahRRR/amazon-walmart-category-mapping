"""
将新 spec 的 9 个新 PT 应用到 v5.2，生成 v5.3。

9 个新 PT 全是汽车件，其中 7 个在 v5.2 里有清晰对应叶子可升级。
剩下 Custom Wheels / Factory Wheels / Air Conditioning Compressors (整机) /
Headlight Assemblies / Power Steering Pumps 因 Amazon 无对应清晰叶子，暂不升级。
"""
import os
import pandas as pd

V52 = os.path.expanduser('~/Downloads/mapping_detail_v5.2.xlsx')
V53 = os.path.expanduser('~/Downloads/mapping_detail_v5.3.xlsx')

# (browse_node_id, new_category, new_ptg, new_pt, new_confidence, note)
UPDATES = [
    ('15726741',  'Vehicles', 'Replacement Parts & Spares',            'Catalytic Converters', '高',
     '[spec升级] 新spec增加专属PT Catalytic Converters'),
    ('46080011',  'Vehicles', 'Brakes',                                 'Disc Brake Calipers', '高',
     '[spec升级] 新spec增加专属PT Disc Brake Calipers'),
    ('46210011',  'Vehicles', 'Brakes',                                 'Disc Brake Calipers', '高',
     '[spec升级] 新spec增加专属PT Disc Brake Calipers'),
    ('15712561',  'Vehicles', 'Replacement Parts & Spares',            'Engine Water Pumps', '高',
     '[spec升级] 新spec增加专属PT Engine Water Pumps'),
    ('15725491',  'Vehicles', 'Replacement Parts & Spares',            'Engine Water Pumps', '高',
     '[spec升级] 新spec增加专属PT Engine Water Pumps'),
    ('2201764011','Vehicles', 'Replacement Electrical Parts & Equipment','Tire Pressure Monitoring System (TPMS) Sensors', '高',
     '[spec升级] 新spec增加专属PT TPMS Sensors'),
    ('2201765011','Vehicles', 'Replacement Electrical Parts & Equipment','Tire Pressure Monitoring System (TPMS) Sensors', '高',
     '[spec升级] 新spec增加专属PT TPMS Sensors'),
]


def main():
    df = pd.read_excel(V52, sheet_name='映射明细', dtype=str, keep_default_na=False)
    print(f'加载 v5.2: {len(df)} 行')

    updated = 0
    for bid, cat, ptg, pt, conf, note in UPDATES:
        mask = df['browse_node_id'] == bid
        if mask.sum() == 0:
            print(f'  ⚠️ browse_node_id={bid} 未找到, 跳过')
            continue
        for i in df[mask].index:
            old_pt = df.at[i, 'Walmart Product Type']
            df.at[i, 'Walmart Category'] = cat
            df.at[i, 'Walmart PTG'] = ptg
            df.at[i, 'Walmart Product Type'] = pt
            df.at[i, '置信度'] = conf
            df.at[i, '备注'] = note
            df.at[i, '匹配方式'] = 'a2w_agent+spec_upgrade'
            print(f'  ✓ {bid} {df.at[i,"Amazon 叶子"]:<30} {old_pt} → {pt}')
            updated += 1

    print(f'\n共升级: {updated} 行')

    # 重排名
    df = df.sort_values(
        ['Walmart Category', 'Walmart PTG', 'Walmart Product Type', 'Amazon 叶子', 'browse_node_id'],
        kind='stable',
    ).reset_index(drop=True)
    df['排名'] = df.groupby(
        ['Walmart Category', 'Walmart PTG', 'Walmart Product Type'], sort=False
    ).cumcount() + 1

    # 写 v5.3
    with pd.ExcelWriter(V53, engine='openpyxl') as w:
        df.to_excel(w, sheet_name='映射明细', index=False)
        summary = df.groupby(['Walmart Category'], as_index=False).agg(
            PT数=('Walmart Product Type', 'nunique'),
            Amazon叶子数=('Amazon 叶子', 'count'),
            高置信度=('置信度', lambda s: (s == '高').sum()),
            中置信度=('置信度', lambda s: (s == '中').sum()),
            低置信度=('置信度', lambda s: (s == '低').sum()),
            无对应=('置信度', lambda s: (s == '无').sum()),
        )
        summary.to_excel(w, sheet_name='按Category汇总', index=False)

    print(f'\n✅ v5.3 已导出: {V53}')
    print(f'   文件大小: {os.path.getsize(V53) / 1024:.1f} KB')

    # 显示新 PT 相关行
    print('\n=== v5.3 中使用的新 PT ===')
    new_pts = {
        'Catalytic Converters', 'Disc Brake Calipers',
        'Engine Water Pumps', 'Tire Pressure Monitoring System (TPMS) Sensors',
    }
    for pt in sorted(new_pts):
        hits = df[df['Walmart Product Type'] == pt]
        print(f'  {pt}: {len(hits)} 行')


if __name__ == '__main__':
    main()
