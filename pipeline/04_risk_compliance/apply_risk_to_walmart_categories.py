"""
把 5 维度风险标签写回飞书 沃尔玛类目 sheet (0bdc8b)

规则：
1. 维度1 中国卖家禁售 (55 PT) → E列 "中国卖家可做" 设为 "否（上架记录回测）"
2. 维度2-5 (品牌锁定/禁售高发/受限需审批/知产高危) →
   - D列 "准入状态" 设为 "禁售"
   - G列 "特殊备注" 追加 🚫前缀 + 具体原因（保留原内容）

PT 在多个维度时合并备注。
"""
import pandas as pd
import pickle
import json
import subprocess
import re
import time

TOKEN = "Gx9HsYEO6hA7cMtK28acVuzonwc"
SHEET = "0bdc8b"

# 1. 加载 PT → 行号映射 (已含原状态)
with open('/tmp/audit/pt_row_map.pkl','rb') as f:
    pt_row = pickle.load(f)

# 2. 加载 5 维度
xl = pd.ExcelFile('/Users/nextderboy/Downloads/PT风险5维度.xlsx')
d1 = pd.read_excel(xl, '1_中国卖家禁售')
d2 = pd.read_excel(xl, '2_品牌锁定')
d3 = pd.read_excel(xl, '3_禁售高发')
d4 = pd.read_excel(xl, '4_受限需审批')
d5 = pd.read_excel(xl, '5_知产高危')

d1_set = set(d1['PT'])
d2_dict = {r['PT']: int(r['纯品牌错误']) for _, r in d2.iterrows()}
d3_dict = {r['PT']: int(r['禁售错误数']) for _, r in d3.iterrows()}
d4_dict = {r['PT']: int(r['限类错误数']) for _, r in d4.iterrows()}
d5_dict = {r['PT']: int(r['知产错误数']) for _, r in d5.iterrows()}

# 计算并准备每个需要更新的行
# updates: { row_idx: { 'D': value, 'E': value, 'G': value } }
updates = {}

# 维度1: 中国卖家可做
for _, r in d1.iterrows():
    pt = r['PT']
    biz_cn = int(r['BIZ-CN次数'])
    if pt not in pt_row: continue
    row_i, _, _, _ = pt_row[pt]
    cell_val = f'否（上架记录回测，BIZ-CN触发{biz_cn}次）'
    updates.setdefault(row_i, {})['E'] = cell_val

# 维度 2-5: 准入状态 + 特殊备注
ban_pts = set(d2_dict.keys()) | set(d3_dict.keys()) | set(d4_dict.keys()) | set(d5_dict.keys())
for pt in ban_pts:
    if pt not in pt_row: continue
    row_i, _, _, original_note = pt_row[pt]

    # 拼装原因
    reasons = []
    if pt in d2_dict:
        reasons.append(f'品牌锁定({d2_dict[pt]})')
    if pt in d3_dict:
        reasons.append(f'禁售高发({d3_dict[pt]})')
    if pt in d4_dict:
        reasons.append(f'受限需审批({d4_dict[pt]})')
    if pt in d5_dict:
        reasons.append(f'知产高危({d5_dict[pt]})')

    # 准入状态 = 禁售
    updates.setdefault(row_i, {})['D'] = '禁售'

    # 特殊备注：在原内容前追加 🚫前缀
    new_prefix = f'🚫{"|".join(reasons)}'
    if original_note:
        # 已有备注，避免重复添加同样的前缀
        if not str(original_note).startswith('🚫'):
            new_note = f'{new_prefix} | {original_note}'
        else:
            # 已经有🚫前缀，更新它
            # 找到第一个 " | " 后追加保留尾部
            parts = str(original_note).split(' | ', 1)
            new_note = new_prefix + ((' | ' + parts[1]) if len(parts) > 1 else '')
    else:
        new_note = new_prefix
    updates.setdefault(row_i, {})['G'] = new_note

print(f'共需更新 {len(updates)} 行')
print(f'  含 E列(中国卖家可做): {sum(1 for v in updates.values() if "E" in v)}')
print(f'  含 D列(准入状态): {sum(1 for v in updates.values() if "D" in v)}')
print(f'  含 G列(特殊备注): {sum(1 for v in updates.values() if "G" in v)}')

# 3. 用 values_batch_update 批量写
# 单次最多 5000 格，按 60 行/批组装（每行最多 3 个单元格）
def submit_batch(value_ranges):
    body = {"valueRanges": value_ranges}
    r = subprocess.run(
        ['lark-cli','api','POST',
         f'/open-apis/sheets/v2/spreadsheets/{TOKEN}/values_batch_update',
         '--as','bot','--data', json.dumps(body, ensure_ascii=False)],
        capture_output=True, text=True, timeout=60
    )
    ok = bool(re.search(r'"code"\s*:\s*0', r.stdout))
    return ok, r.stdout[:300]

# 把所有更新打包成 valueRanges
batch_size = 80
items = sorted(updates.items())
print(f'\n开始批量写入...')
fail_count = 0
for s in range(0, len(items), batch_size):
    chunk = items[s:s+batch_size]
    value_ranges = []
    for row_i, cells in chunk:
        for col, val in cells.items():
            value_ranges.append({
                'range': f'{SHEET}!{col}{row_i}:{col}{row_i}',
                'values': [[val]],
            })
    ok, msg = submit_batch(value_ranges)
    print(f'  批 {s//batch_size + 1}: {len(chunk)} 行 {len(value_ranges)} 格 {"✓" if ok else "❌"}')
    if not ok:
        print(f'    错误: {msg}')
        fail_count += 1
        if fail_count >= 3:
            print('连续失败 3 次，中止')
            break
    else:
        fail_count = 0
    time.sleep(0.2)

print('\n✅ 完成')
print(f'\n影响 PT:')
print(f'  维度1 中国卖家禁售: {len(d1)}')
print(f'  维度2 品牌锁定: {len(d2)}')
print(f'  维度3 禁售高发: {len(d3)}')
print(f'  维度4 受限需审批: {len(d4)}')
print(f'  维度5 知产高危: {len(d5)}')
print(f'  唯一 PT 总数: {len(d1_set | ban_pts)}')
