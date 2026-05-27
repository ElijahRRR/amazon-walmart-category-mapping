"""
为儿童产品 PT 补充 CPC 认证到 沃尔玛类目 sheet 必需认证列 (F)

CPC = Children's Product Certificate (CPSIA Section 102)
- 适用范围: ≤12 岁儿童产品
- 法规: 16 CFR Part 1250
- 要求: 制造商/进口商出具书面证书 + CPSC 认可实验室第三方测试 + 永久追踪标签

子类附加测试:
- 玩具 → ASTM F963-23
- 婴儿床 → ASTM F1169 / F2194
- 推车 → ASTM F833
- Play Yard → ASTM F406
- 儿童睡衣 → 16 CFR 1615/1616 阻燃
- 儿童家具 → 16 CFR 1500.18(a)(9) 稳定性
- 婴儿服装 → 16 CFR 1610 易燃性

对每个目标 PT:
- 若现有必需认证已含 "CPSIA" / "CPC" → 跳过
- 否则在前面追加 CPC 套件，保留原内容（用 ' | ' 分隔）
"""
import subprocess
import json
import re
import time

TOKEN = 'Gx9HsYEO6hA7cMtK28acVuzonwc'
SHEET = '0bdc8b'

# 基础 CPC 字段
CPC_BASE = "CPSIA General Certificate of Conformity (CPC/GCC) | 第三方 CPSC 实验室测试报告 | 永久追踪标签 (Tracking Label)"


def extra_for_pt(cat, ptg, pt):
    """根据 PT 类型决定附加测试"""
    pt_l = pt.lower()
    ptg_l = ptg.lower()
    extras = []

    # 玩具
    if cat == 'Toys' and 'play tents' not in pt_l and 'play vehicles' not in pt_l:
        extras.append('ASTM F963-23')
    elif 'toy' in pt_l:
        extras.append('ASTM F963-23')

    # 婴儿床 / Bassinet
    if 'crib' in pt_l or 'bassinet' in pt_l or 'cradle' in pt_l:
        extras.append('16 CFR 1218 (Bassinets) / ASTM F1169 (Cribs)')
    # 推车
    elif 'stroller' in pt_l or 'carriage' in pt_l:
        extras.append('ASTM F833')
    # Play Yard
    elif 'play yard' in pt_l or 'playpen' in pt_l:
        extras.append('ASTM F406')
    # 高脚椅
    elif 'high chair' in pt_l or 'booster' in pt_l:
        extras.append('ASTM F404 / ASTM F2640')
    # 汽车安全座椅
    elif 'car seat' in pt_l:
        extras.append('FMVSS 213 + NHTSA 注册')

    # 儿童睡衣
    if 'pajama' in pt_l or 'sleepwear' in pt_l or 'sleepsack' in pt_l or 'nightgown' in pt_l:
        extras.append('16 CFR 1615 (0-6X) / 1616 (7-14) 阻燃测试')

    # 婴儿服装（非睡衣）
    if cat == 'Fashion' and any(k in pt_l for k in ['bodysuit','onesie','layette']):
        extras.append('16 CFR 1610 易燃性测试')

    # 儿童家具
    if cat == 'Furniture' or 'furniture' in ptg_l:
        if 'kids' in pt_l or 'children' in pt_l or 'toddler' in pt_l:
            extras.append('16 CFR 1500.18(a)(9) 儿童家具稳定性')

    # 邻苯酸酯 / 铅 - 这些是所有儿童产品都需要的，不再单独列（CPSIA 已涵盖）

    return ' | '.join(extras) if extras else ''


def needs_cpc_update(current):
    """已有 CPSIA 或 CPC 字眼则不更新"""
    if not current:
        return True
    s = str(current).lower()
    return not ('cpsia' in s or 'cpc' in s or 'children\'s product certificate' in s)


def build_new_cert(current, cpc_full):
    """合并：CPC 套件在前，保留原有内容（去重）"""
    if not current:
        return cpc_full
    # 切分现有
    existing = [x.strip() for x in str(current).split('|') if x.strip()]
    new_parts = [x.strip() for x in cpc_full.split('|') if x.strip()]
    # 去重（保留新顺序，已有的跳过）
    combined = list(new_parts)
    for e in existing:
        # 已存在的不重复
        if not any(e in c or c in e for c in combined):
            combined.append(e)
    return ' | '.join(combined)


def main():
    # 1. 读 沃尔玛类目 sheet
    r = subprocess.run(
        ['lark-cli','api','GET',
         f'/open-apis/sheets/v2/spreadsheets/{TOKEN}/values/{SHEET}!A1:G7100',
         '--as','bot'], capture_output=True, text=True, timeout=60)
    data = json.loads(r.stdout[r.stdout.find('{'):])
    rows = data['data']['valueRange']['values']

    # 2. 识别儿童 PT
    updates = []  # (row_idx, pt, new_cert_value)
    for i, row in enumerate(rows[1:], 2):
        if not row or len(row)<3 or not row[2]:
            continue
        cat = (row[0] or '').strip()
        ptg = (row[1] or '').strip()
        pt = str(row[2]).strip()
        current_cert = str(row[5] if len(row)>5 else '').strip()

        # 判定是否儿童 PT
        is_child = False
        if cat == 'Baby':
            is_child = True
        elif cat == 'Toys':
            if not any(k in pt for k in ['Casino','Poker','Adult','Roulette','Mahjong','Bingo','Dart','Billiard']):
                is_child = True
        elif cat == 'Fashion' and any(k in pt for k in ['Baby','Infant','Toddler','Kids','Children','Youth','Junior']):
            is_child = True
        elif cat == 'Furniture' and any(k in pt for k in ['Crib','Bassinet','Cradle','Kids','Toddler','Baby','Children','High Chair','Booster','Bunk','Playpen','Play Yard']):
            is_child = True
        elif cat == 'Home' and any(k in pt for k in ['Baby','Infant','Crib','Toddler']):
            is_child = True
        elif any(k in pt for k in ["Children's ","Kids ","Baby ","Infant ","Toddler ","Youth ",'Pediatric ']):
            is_child = True

        if not is_child:
            continue
        if not needs_cpc_update(current_cert):
            continue  # 已有 CPC

        extras = extra_for_pt(cat, ptg, pt)
        cpc_full = CPC_BASE + (f' | {extras}' if extras else '')
        new_cert = build_new_cert(current_cert, cpc_full)
        updates.append((i, pt, new_cert))

    print(f'需更新 PT 数: {len(updates)}')

    # 3. 分批写飞书 (F列 = 必需认证)
    BATCH = 100
    fail = 0
    for s in range(0, len(updates), BATCH):
        chunk = updates[s:s+BATCH]
        value_ranges = [
            {'range': f'{SHEET}!F{ri}:F{ri}', 'values': [[v]]}
            for ri, _, v in chunk
        ]
        body = json.dumps({'valueRanges': value_ranges}, ensure_ascii=False)
        resp = subprocess.run(
            ['lark-cli','api','POST',
             f'/open-apis/sheets/v2/spreadsheets/{TOKEN}/values_batch_update',
             '--as','bot','--data', body],
            capture_output=True, text=True, timeout=60)
        ok = bool(re.search(r'"code"\s*:\s*0', resp.stdout))
        print(f'  批 {s//BATCH + 1}: {len(chunk)} 行 {"✓" if ok else "❌ "+resp.stdout[:200]}')
        if not ok:
            fail += 1
            if fail >= 3:
                print('连续失败 3 次，中止')
                break
        else:
            fail = 0
        time.sleep(0.2)

    print(f'\n✅ 完成 ({len(updates)} 个 PT 已补 CPC)')


if __name__ == '__main__':
    main()
