#!/usr/bin/env python3
"""
在 v15 "特殊备注" 列前追加 Trust & Safety 抽查风险提示
==========================================================

Walmart T&S Team 实际抽查高发类目:
  🔴 高危 (抽查概率 ≥ 50%, 48h 内必须响应):
     - 电加热/电动/电池类 → UL/ETL/NRTL 证书 + UN 38.3
     - 儿童用品 (0-12 岁) → CPC + CPSIA + ASTM F963 Test Report
     - 食品/膳食补充 → FDA Facility Registration + Nutrition Facts
     - 化妆品/护肤 → FDA MoCRA (2024.7 生效) + Responsible Person
     - 医疗器械 → FDA 510(k) / Establishment Registration

  🟡 中危 (抽查概率 10-30%):
     - 激光/射频/无线 → FCC 认证
     - 美容设备 (电动) → UL/ETL
     - 户外燃具/煤油 → EPA 认证
     - 农药/除虫 → EPA FIFRA

  🟢 低危 (抽查概率 < 5%):
     - 普通非电器服装/饰品/家居 — 不入表

判定逻辑:
  1. 读 PT 模板必填字段 (硬证据) — has_nrtl_listing_certification, ageGroup, hasBatteries
  2. PT 名/PTG 关键词匹配 (辅助)
  3. 生成 "⚠️ T&S高危[电气]: 被抽查需上传UL/ETL + 测试报告(48h内)"
  4. 追加到特殊备注列 (保留原有内容)

输出 v16.
"""
import pandas as pd
import json
import re

V15 = "/Users/nextderboy/Downloads/Amazon_to_Walmart_Category_Mapping_v15.xlsx"
V16 = "/Users/nextderboy/Downloads/Amazon_to_Walmart_Category_Mapping_v16.xlsx"
PT_TEMPLATES = "/Users/nextderboy/Downloads/pt_templates/pt_templates_full.json"


print("加载 v15...")
all_sheets = pd.read_excel(V15, sheet_name=None)
df = all_sheets["完整映射表"]
print(f"  {len(df)} × {len(df.columns)}")

print("加载 PT 模板必填字段...")
with open(PT_TEMPLATES, "r") as f:
    templates = json.load(f)
print(f"  {len(templates)} PT")

# 每个 PT 的必填字段集
pt_required = {}
for pt, t in templates.items():
    pt_required[pt] = set(t["required_fields"])


# ============= 关键词组 =============
# 电气/加热关键词 (触发 UL/ETL 抽查)
ELECTRIC_KW = [
    "electric", "heater", "dryer", "iron", "cord", "plug", "charger", "power",
    "motor", "lamp", "light", "led", "battery", "cordless", "rechargeable",
    "generator", "fan", "vacuum", "washer", "stove", "oven", "microwave",
    "toaster", "kettle", "blender", "mixer", "coffee maker", "slow cooker",
    "heating pad", "curling", "flat iron", "clipper", "shaver", "hairdryer",
    "electronic", "wireless", "bluetooth",
]

# 儿童关键词 (触发 CPC/CPSIA)
CHILD_KW = [
    "toy", "baby", "infant", "kid", "child", "children", "youth", "teen",
    "crib", "stroller", "car seat", "high chair", "booster", "playpen",
    "pacifier", "teether", "bib", "bottle", "diaper", "onesie", "nursery",
    "doll", "puzzle", "game", "plush", "stuffed animal", "bouncer",
    "swing", "walker", "tricycle",
]

# 锂电池关键词
LITHIUM_KW = [
    "lithium", "li-ion", "li ion", "rechargeable", "power bank", "powerbank",
    "18650", "battery pack", "laptop battery",
]

# 食品/膳食类 PTG (人类食用) — 必须是"吃进肚子"的
# 注意: "coffee"/"tea" 不能松散匹配, 因为会命中咖啡机/茶具等器具
# 改用完整短语, 只匹配 Coffee & Tea 这种精确 PTG
FOOD_PTG = [
    "food & beverage", "grocery", "beverage", "snack", "drink", "supplement",
    "vitamin", "nutrition", "dietary", "protein",
    "coffee & tea", "coffee and tea",  # 精确短语, 避免误触
    "baby food", "infant formula",
]

# 食品 PTG 黑名单 — 即使匹配上了, 这些 PTG 实际是餐具/家电/配件, 不是食品本身
NON_FOOD_PTG_BLACKLIST = [
    "appliance",      # Beverage & Liquid Appliances / Coffee and Tea Appliances
    "tableware",      # Beverage Tableware
    "accessor",       # Coffee and Tea Appliances & Accessories
    "cookware", "bakeware", "dishware", "flatware",
    "utensil", "kitchen tool", "barware", "glassware",
    "serving", "drinkware",
]

# PT 名含这些词 = 器具/容器, 不是食品本身
UTENSIL_PT_KW = [
    "cup", "mug", "saucer", "kettle", "pot", "teapot",
    "maker", "machine", "brewer", "grinder", "press",
    "filter", "infuser", "strainer", "dispenser", "decanter",
    "carafe", "pitcher", "urn", "tamper", "frother", "steamer",
    "warmer", "caddy", "rack", "holder", "cozy", "cozie",
    "stirrer", "scoop", "coaster", "set & saucer", "tea bowl",
    "lid", "gasket", "basket", "insert", "part", "percolator",
    "siphon", "dripper",
]

# 配件类 — 即使 PT 名含 food 也不算食品本身
NON_FOOD_ACCESSORIES = [
    "mat", "bowl", "feeder", "dispenser", "container", "storage",
    "tray", "utensil", "scoop", "tool",
]

# 宠物食品关键词 (宠物食品归 FDA CVM, 要求较宽松)
PET_FOOD_PTS = [
    "dog food", "dog treats", "cat food", "cat treats", "bird food", "bird seed",
    "bird treats", "fish food", "poultry feed", "animal feed", "small animal food",
    "hummingbird nectar", "butterfly nectar", "horse feed", "livestock feed",
    "pet food", "pet treats",
]

# 化妆品/护肤 PTG (真正接触皮肤的)
COSMETIC_PTG = [
    "cosmetics", "skin care", "skincare", "makeup", "make-up",
    "fragrance", "perfume", "cologne", "sunscreen",
]

# 美容工具/梳刷类 — 虽然归 Beauty 但不是 MoCRA 化妆品
BEAUTY_TOOL_KW = [
    "brush", "comb", "mirror", "sponge", "applicator", "tool",
    "accessory", "holder", "case", "bag", "organizer",
    "clipper", "scissor", "tweezer", "curler",
]

# 医疗器械
MEDICAL_KW = [
    "medical", "therapeutic", "diagnostic", "surgical", "orthopedic",
    "hearing aid", "blood pressure", "glucose", "thermometer", "nebulizer",
    "cpap", "stethoscope", "otoscope", "oximeter", "pulse",
    "first aid", "bandage", "syringe", "needle", "condom",
]

# 激光/射频
FCC_KW = [
    "laser", "radio", "walkie", "transceiver", "transmitter",
    "antenna", "rfid", "gps", "router", "modem",
]

# 农药/EPA
EPA_KW = [
    "pesticide", "insecticide", "herbicide", "fungicide",
    "repellent", "fertilizer", "disinfect",
]


def classify_ts_risk(pt_name, ptg, category, required_fields):
    """返回抽查风险清单 (list of (等级, 类型, 说明))"""
    pt_lower = pt_name.lower()
    ptg_lower = str(ptg).lower()
    cat_lower = str(category).lower()
    risks = []

    # === 硬证据: PT 模板必填字段 ===
    has_nrtl_req = "has_nrtl_listing_certification" in required_fields
    has_age = any(f in required_fields for f in
                  ["ageGroup", "minimumRecommendedAge", "maximumRecommendedAge"])
    has_battery = any(f in required_fields for f in
                      ["hasBatteries", "batteriesRequired"])

    # === 1. 电气认证 (UL/ETL/NRTL) ===
    # 判定: PT 模板含 has_nrtl_listing_certification 必填 && PT 名含电气关键词
    # 注意: has_nrtl 本身 958 个 PT 都填, 不能只靠它, 必须叠加 PT 名或 PTG 判断
    is_electric_pt = any(k in pt_lower for k in ELECTRIC_KW) or \
                     any(k in ptg_lower for k in ["electric", "appliance", "power tool", "lighting"])
    if has_nrtl_req and is_electric_pt:
        risks.append(("🔴", "电气认证",
                      "UL/ETL/NRTL 证书 + 测试报告 (48h内)"))

    # === 2. 儿童用品 (CPC/CPSIA/ASTM F963) ===
    # 排除: Pet Toys / Dog Toys / Cat Toys 等宠物类
    is_pet_related = "pet" in ptg_lower or "animal" in ptg_lower or \
                     "dog" in pt_lower.split() or "cat" in pt_lower.split() or \
                     "pet" in pt_lower or "bird" in pt_lower or "fish" in pt_lower
    is_child_ptg = any(k in ptg_lower for k in ["baby", "toy", "kid", "infant"]) or \
                   any(k in cat_lower for k in ["baby", "toy"])
    is_child_pt = any(k in pt_lower for k in CHILD_KW)
    if not is_pet_related and ((has_age and is_child_pt) or is_child_ptg):
        risks.append(("🔴", "儿童用品",
                      "CPC证书 + CPSIA铅镉测试报告 + ASTM F963玩具测试"))

    # === 3. 锂电池 (UN 38.3) — 只匹配锂电池/充电宝主品 ===
    has_lithium_kw = any(k in pt_lower for k in LITHIUM_KW)
    # 必须 PT 名本身含 lithium/rechargeable/power bank/battery pack, 而不是"用电池的设备"
    if has_lithium_kw or "power bank" in pt_lower or pt_lower.endswith("batteries"):
        risks.append(("🔴", "锂电池",
                      "UN 38.3 运输测试 + MSDS"))

    # === 4a. 宠物食品 (FDA CVM, 要求较宽松) ===
    is_pet_food = any(pt_lower == pf or pt_lower.rstrip("s") == pf.rstrip("s")
                      for pf in PET_FOOD_PTS)
    # 过滤配件类 (Pet Food Mats 这种)
    is_accessory = any(pt_lower.endswith(" " + acc) or pt_lower.endswith(" " + acc + "s")
                       for acc in NON_FOOD_ACCESSORIES)

    if is_pet_food and not is_accessory:
        risks.append(("🟡", "宠物食品",
                      "AAFCO营养声明标签 + 中文/英文双语成分"))

    # === 4b. 人类食品/膳食补充 (FDA FSMA) ===
    # 排除: PTG/PT 含 Animal/Pet/Bird 的宠物营养品
    is_animal_context = "animal" in ptg_lower or "pet" in ptg_lower or \
                        "bird" in ptg_lower or "animal" in pt_lower or \
                        "pet" in pt_lower or "dog " in pt_lower or "cat " in pt_lower
    # 排除: PTG 是餐具/家电/配件 (咖啡杯/茶壶/咖啡机等)
    is_food_utensil_ptg = any(k in ptg_lower for k in NON_FOOD_PTG_BLACKLIST)
    # 排除: PT 名含器具关键词 (Cups, Mugs, Makers, Grinders 等)
    is_food_utensil_pt = any(k in pt_lower for k in UTENSIL_PT_KW)

    is_human_food_ptg = any(k in ptg_lower for k in FOOD_PTG)
    is_human_food_cat = "food" in cat_lower and "pet" not in cat_lower and "animal" not in cat_lower
    is_supplement = any(k in pt_lower for k in ["supplement", "vitamin", "protein powder"])
    is_human_food = (is_human_food_ptg or is_human_food_cat or is_supplement) and \
                    not is_pet_food and not is_accessory and not is_animal_context and \
                    not is_food_utensil_ptg and not is_food_utensil_pt
    if is_human_food:
        risks.append(("🔴", "食品/膳食",
                      "FDA FSMA工厂注册 + Nutrition Facts标签 + FSVP进口商"))

    # === 5. 化妆品 (FDA MoCRA 2024.7 生效) ===
    # 只匹配 PTG 精确含化妆品关键词, 且 PT 不是美容工具
    is_cosmetic_ptg = any(k in ptg_lower for k in COSMETIC_PTG)
    is_beauty_tool = any(k in pt_lower for k in BEAUTY_TOOL_KW)
    # PT 本身必须是接触皮肤的品 (lotion/cream/serum/mask/lipstick 等)
    is_cosmetic_product = any(k in pt_lower for k in [
        "lotion", "cream", "serum", "mask", "lipstick", "foundation", "mascara",
        "eyeshadow", "blush", "concealer", "primer", "toner", "cleanser",
        "moisturizer", "sunscreen", "perfume", "cologne", "fragrance",
        "shampoo", "conditioner", "body wash", "deodorant", "scrub",
        "essence", "ampoule", "eyeliner", "eyebrow", "nail polish",
    ])
    # 排除 PTG 含 Animal/Pet 的宠物美容用品 + 艺术颜料/DIY 原料 + 容器
    is_animal_beauty = "animal" in ptg_lower or "pet" in ptg_lower
    is_art_or_diy = any(k in ptg_lower for k in ["art", "craft", "making supplies", "tangible art"])
    is_container = any(k in pt_lower for k in ["dropper", "bottle", "jar", "tube", "pump"])
    if (is_cosmetic_ptg or is_cosmetic_product) and \
       not is_beauty_tool and not is_electric_pt and \
       not is_animal_beauty and not is_art_or_diy and not is_container:
        risks.append(("🔴", "化妆品",
                      "FDA MoCRA工厂注册 + 美国Responsible Person + INCI成分"))

    # === 6. 医疗器械 (FDA) ===
    # 排除缝纫/编织/钓鱼针
    is_sewing_context = any(k in ptg_lower for k in [
        "needle", "sewing", "knit", "crochet", "fishing"
    ]) or any(k in pt_lower for k in [
        "sewing", "knitting", "crochet", "felting", "fly tying"
    ])
    # 排除含 Eyebrow 的美容针 (文眉)
    if "eyebrow" in pt_lower:
        is_sewing_context = True
    is_medical = any(k in pt_lower for k in MEDICAL_KW) or \
                 any(k in ptg_lower for k in ["medical", "health care"])
    if is_medical and not is_sewing_context:
        risks.append(("🔴", "医疗器械",
                      "FDA 510(k)或Establishment注册 + UDI 码"))

    # === 7. FCC 认证 (激光/射频) ===
    has_fcc_kw = any(k in pt_lower for k in FCC_KW)
    if has_fcc_kw:
        risks.append(("🟡", "FCC认证",
                      "FCC ID + SDoC/Part15测试报告"))

    # === 8. EPA 认证 (农药/燃具) ===
    has_epa_kw = any(k in pt_lower for k in EPA_KW)
    if has_epa_kw:
        risks.append(("🟡", "EPA认证",
                      "EPA注册号 + FIFRA 标签 (中国卖家难通过)"))

    return risks


# ============= 生成备注 =============
new_notes = []
risk_stats = {"电气认证": 0, "儿童用品": 0, "锂电池": 0, "食品/膳食": 0,
              "化妆品": 0, "医疗器械": 0, "FCC认证": 0, "EPA认证": 0}
none_count = 0

for _, row in df.iterrows():
    pt = row["Walmart Product Type"]
    ptg = row.get("Walmart PTG", "")
    cat = row.get("Walmart Category", "")
    orig_note = row.get("特殊备注", "")
    if pd.isna(orig_note):
        orig_note = ""

    reqs = pt_required.get(pt, set())
    risks = classify_ts_risk(pt, ptg, cat, reqs)

    if not risks:
        new_notes.append(orig_note if orig_note else "")
        none_count += 1
        continue

    for _, rtype, _ in risks:
        risk_stats[rtype] = risk_stats.get(rtype, 0) + 1

    # 拼装: [⚠️T&S抽查: 电气认证/UL+ETL(48h) | 儿童/CPC+CPSIA]
    warn_parts = []
    for lvl, rtype, action in risks:
        warn_parts.append(f"{rtype}({action})")
    warning = "⚠️T&S抽查[" + (" | ".join(warn_parts)) + "]"

    if orig_note:
        new_notes.append(f"{warning} / {orig_note}")
    else:
        new_notes.append(warning)

df["特殊备注"] = new_notes

print(f"\n=== 抽查风险统计 ===")
for rtype, cnt in sorted(risk_stats.items(), key=lambda x: -x[1]):
    print(f"  {rtype}: {cnt} PT")
print(f"  无抽查风险: {none_count} PT")

print(f"\n=== 特殊备注样例 (前15) ===")
shown = 0
for i, n in enumerate(new_notes):
    if n and "T&S抽查" in n and shown < 15:
        pt = df.iloc[i]["Walmart Product Type"]
        print(f"  [{pt}] {n[:180]}")
        shown += 1

# ============= 保存 v16 =============
print(f"\n保存 v16...")
with pd.ExcelWriter(V16, engine="openpyxl") as w:
    df.to_excel(w, sheet_name="完整映射表", index=False)
    for name, d in all_sheets.items():
        if name == "完整映射表":
            continue
        d.to_excel(w, sheet_name=name, index=False)
print(f"✓ {V16}")
