"""
Walmart Product Type 查询工具
==============================
使用方法：
    python walmart_category_lookup.py --input 新产品.csv --output 匹配结果.xlsx

输入 CSV 需要包含以下列（列名可以不同，见 COLUMN_MAP 配置）：
    - ASIN
    - 畅销排名（BSR）
    - 类目路径树

依赖文件（放在同目录下或修改路径）：
    - walmart_all_stores_20260402_1557.xlsx  ← 沃尔玛真实数据（构建索引用）
    - batch_20260402_081437.csv              ← Amazon采集数据（构建索引用）
"""

import pandas as pd
import re
import warnings
import argparse
import json
from pathlib import Path

warnings.filterwarnings('ignore')

# ── 配置 ──────────────────────────────────────────────
WM_FILE  = '/Users/nextderboy/Downloads/walmart_all_stores_20260402_1557.xlsx'
AMZ_FILE = '/Users/nextderboy/Downloads/batch_20260402_081437.csv'

# 输入CSV的列名映射（左边=你的列名，右边=内部字段名）
COLUMN_MAP = {
    'ASIN (商品ID)': 'asin',
    '畅销排名':      'bsr_raw',
    '类目路径树':    'category_path',
    '商品标题':      'title',
}
# ──────────────────────────────────────────────────────

def parse_bsr(x):
    if pd.isna(x): return None
    m = re.findall(r'#[\d,]+\s+in\s*([^#$\n]+)', str(x))
    return m[-1].strip().rstrip('.') if m else None

def get_seg(x, n):
    if pd.isna(x): return None
    parts = str(x).split('>')
    return parts[n].strip() if len(parts) > n else None

def build_index(wm_file, amz_file):
    """从沃尔玛真实数据 + Amazon采集数据构建查询索引"""
    print('正在构建查询索引...')

    wm = pd.read_excel(wm_file, sheet_name='全部商品')
    # 兼容旧版列名 'SKU(ASIN)' 和新版列名 'sku'
    for sku_col in ['SKU(ASIN)', 'sku']:
        if sku_col in wm.columns:
            break
    else:
        raise ValueError(f"Excel 中找不到 SKU 列（期望 'SKU(ASIN)' 或 'sku'），实际列: {list(wm.columns)}")
    wm_map = wm[[sku_col, 'productType']].dropna()
    wm_map = wm_map.rename(columns={sku_col: 'asin'})
    wm_map['asin'] = wm_map['asin'].str.strip()
    wm_map = wm_map.drop_duplicates('asin')

    amz = pd.read_csv(amz_file, encoding='utf-8-sig', low_memory=False)
    amz = amz.rename(columns={k: v for k, v in COLUMN_MAP.items() if k in amz.columns})
    amz['asin'] = amz['asin'].astype(str).str.strip()
    amz['bsr_leaf']  = amz['bsr_raw'].apply(parse_bsr)
    amz['path_leaf'] = amz['category_path'].apply(lambda x: str(x).split('>')[-1].strip() if pd.notna(x) else None)
    amz['path_l2']   = amz['category_path'].apply(lambda x: get_seg(x, 1))
    amz['path_l1']   = amz['category_path'].apply(lambda x: get_seg(x, 0))

    merged = amz.merge(wm_map, on='asin', how='inner')
    merged = merged[merged['productType'] != 'default'].copy()

    def make_index(df, key_col):
        idx = {}
        for key, grp in df.dropna(subset=[key_col]).groupby(key_col):
            vc = grp['productType'].value_counts()
            total = vc.sum()
            idx[key.lower()] = [(pt, int(c), round(c / total, 3)) for pt, c in vc.items()]
        return idx

    bsr_index  = make_index(merged, 'bsr_leaf')
    leaf_index = make_index(merged, 'path_leaf')
    l2_index   = make_index(merged, 'path_l2')

    print(f'  BSR叶子索引: {len(bsr_index)} 条')
    print(f'  路径叶子索引: {len(leaf_index)} 条')
    print(f'  L2索引: {len(l2_index)} 条')
    return bsr_index, leaf_index, l2_index


def lookup(bsr_leaf, path_leaf, path_l2, bsr_index, leaf_index, l2_index, top_n=3):
    """
    查询 Walmart PT
    优先级：BSR叶子 > 路径叶子 > L2
    返回: [(pt, pct, count, conf, signal), ...]
    """
    for key, index, signal in [
        (bsr_leaf,  bsr_index,  'BSR叶子'),
        (path_leaf, leaf_index, '路径叶子'),
        (path_l2,   l2_index,   'L2类目'),
    ]:
        if not key:
            continue
        hits = index.get(str(key).lower())
        if not hits:
            continue

        results = []
        for pt, count, pct in hits[:top_n]:
            if pct >= 0.8 and count >= 10:   conf = '高'
            elif pct >= 0.6 and count >= 5:  conf = '中'
            elif count >= 3:                  conf = '低'
            else:                             conf = '参考'
            results.append({
                'walmart_pt': pt,
                'pct': pct,
                'count': count,
                'conf': conf,
                'signal': signal,
            })
        return results

    return [{'walmart_pt': '未找到', 'pct': 0, 'count': 0, 'conf': '未知', 'signal': '无'}]


def match_batch(input_file, output_file, wm_file=WM_FILE, amz_file=AMZ_FILE):
    """批量匹配主函数"""
    bsr_index, leaf_index, l2_index = build_index(wm_file, amz_file)

    print(f'\n读取输入文件: {input_file}')
    if str(input_file).endswith('.csv'):
        df = pd.read_csv(input_file, encoding='utf-8-sig', low_memory=False)
    else:
        df = pd.read_excel(input_file)

    # 列名映射
    df = df.rename(columns={k: v for k, v in COLUMN_MAP.items() if k in df.columns})

    if 'bsr_raw' in df.columns:
        df['bsr_leaf'] = df['bsr_raw'].apply(parse_bsr)
    else:
        df['bsr_leaf'] = None

    if 'category_path' in df.columns:
        df['path_leaf'] = df['category_path'].apply(lambda x: str(x).split('>')[-1].strip() if pd.notna(x) else None)
        df['path_l2']   = df['category_path'].apply(lambda x: get_seg(x, 1))
    else:
        df['path_leaf'] = None
        df['path_l2']   = None

    print(f'共 {len(df)} 条产品，开始匹配...')

    rows = []
    for _, row in df.iterrows():
        results = lookup(
            row.get('bsr_leaf'), row.get('path_leaf'), row.get('path_l2'),
            bsr_index, leaf_index, l2_index
        )
        top = results[0]
        alt = results[1] if len(results) > 1 else {}
        alt2 = results[2] if len(results) > 2 else {}

        rows.append({
            'ASIN':          row.get('asin', ''),
            '商品标题':       row.get('title', '')[:80] if row.get('title') else '',
            'BSR叶子':       row.get('bsr_leaf', ''),
            '路径叶子':      row.get('path_leaf', ''),
            '推荐Walmart PT':      top.get('walmart_pt', ''),
            '置信度':              top.get('conf', ''),
            '匹配占比':            f"{top.get('pct', 0):.0%}",
            '样本数':              top.get('count', 0),
            '依据信号':            top.get('signal', ''),
            '备选PT1':             alt.get('walmart_pt', ''),
            '备选占比1':           f"{alt.get('pct', 0):.0%}" if alt else '',
            '备选PT2':             alt2.get('walmart_pt', ''),
            '备选占比2':           f"{alt2.get('pct', 0):.0%}" if alt2 else '',
        })

    df_out = pd.DataFrame(rows)

    # 统计
    conf_counts = df_out['置信度'].value_counts()
    print('\n匹配结果统计:')
    for k, v in conf_counts.items():
        print(f'  {k}: {v} 条 ({v/len(df_out):.1%})')

    # 写出
    with pd.ExcelWriter(output_file, engine='openpyxl') as writer:
        df_out.to_excel(writer, sheet_name='匹配结果', index=False)

        # 统计 sheet
        pd.DataFrame({
            '置信度': list(conf_counts.index),
            '数量': list(conf_counts.values),
            '占比': [f'{v/len(df_out):.1%}' for v in conf_counts.values],
        }).to_excel(writer, sheet_name='统计', index=False)

    print(f'\n✓ 结果已保存: {output_file}')
    return df_out


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Walmart Product Type 批量匹配工具')
    parser.add_argument('--input',  required=True, help='输入CSV/Excel文件路径')
    parser.add_argument('--output', default='walmart_pt_matched.xlsx', help='输出Excel文件路径')
    parser.add_argument('--wm',     default=WM_FILE,  help='沃尔玛数据文件路径')
    parser.add_argument('--amz',    default=AMZ_FILE, help='Amazon采集数据文件路径')
    args = parser.parse_args()

    match_batch(args.input, args.output, args.wm, args.amz)
