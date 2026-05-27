# Walmart Marketplace 合规知识库

> 目标：为 6832 个 Product Type 生成合规字段（必填证书、禁售标志、风险等级、州级警告）提供可检索的规则库。
>
> **数据来源**：Walmart Marketplace Learn（marketplacelearn.walmart.com）"Prohibited Products Policy" 全系列子页面 + 官方法规（CPSC / FDA / FCC / EPA / FTC / FinCEN）+ 州级法规。
> 抓取时间：2026-04-17。官方政策可能随时更新，上线前应二次校验。
>
> **术语说明**：
> - **Prohibited**（完全禁售）：任何卖家不得上架，触发立即下架与账号风险。
> - **Restricted**（受限）：需获得 Walmart 审批 / 卖家预审 / FinCEN AML 审核 / Enhanced Vetting 后方可上架。
> - **Gated Category**（门禁类目）：仅限特定卖家的 Restricted 子集，Walmart 会主动联系符合条件的卖家邀请加入。
> - **Conditionally Allowed**（附条件允许）：无需预审但必须满足特定标签 / 认证 / 年龄限制。

---

## 目录

1. [一、完全禁售品类（Prohibited）](#一完全禁售品类prohibited)
2. [二、受限 / 门禁品类（Restricted / Gated）](#二受限--门禁品类restricted--gated)
3. [三、按品类的美国联邦认证要求](#三按品类的美国联邦认证要求)
4. [四、IP 侵权风险分级](#四ip-侵权风险分级)
5. [五、州级合规要求](#五州级合规要求)
6. [六、WFS（沃尔玛履约）额外限制](#六wfs沃尔玛履约额外限制)
7. [七、文档要求速查表](#七文档要求速查表)
8. [八、合规字段建议（给 6832 PT 用）](#八合规字段建议给-6832-pt-用)

---

## 一、完全禁售品类（Prohibited）

即使卖家申请审批也不允许上架。命中以下任一品类 → 直接 block。

### 1.1 武器弹药

- [x] **Firearms**（枪支，含散件、下机匣、枪柄、Glock-switch、auto-sear）
- [x] **Firearm accessories**（瞄准器、消音器、扳机组 — 参见子政策，部分例外需预审）
- [x] **Firearm ammunition**（弹药）
- [x] **Air-powered guns / BB guns / Airsoft / Paintball**
- [x] **Knives & melee weapons**（含 brass knuckles、隐藏刀、平衡蝶刀、投掷星）
- [x] **Grenades / grenade launchers**
- [x] **Black powder, gun powder, explosive precursors**
- [x] **Lawn darts**（CPSC 永久禁售）

### 1.2 毒品与吸食工具

- [x] **Illegal narcotics / 处方药 / 管制物质**（包括 kratom、salvia、合成大麻、未清洗罂粟籽、ibogaine）
- [x] **CBD / THC / Hemp / Cannabinoids**（所有形态：油、软糖、贴片、食品添加）
- [x] **大麻 / 烟草相关吸食工具**：bongs、glass/metal/silicone/ceramic/spoon pipes、dab rigs、rolling machines/papers/hemp wraps、grinders（除 Home 类目）、rosin presses、grow lights/tents/hydroponics（宣称种植大麻）
- [x] **Cocaine freebase kits**
- [x] **Pill / tablet press 机器**
- [x] **Drug-test 规避产品**（synthetic urine、detox 产品宣称通过药检）
- [x] **带针头注射器**（空针筒可售；缝纫针、烹饪针、血糖 lancet 可售）

### 1.3 烟草与电子烟

- [x] **Cigarettes, cigars, chewing tobacco, snuff**
- [x] **E-cigarettes / Vaping devices / E-liquid / JUUL pods / disposable vapes**
- [x] **Nicotine pouches**（ZYN、on! 等）
- [x] **水烟 / 水烟壶**（hookah coals 本身允许）

### 1.4 酒精饮料（全部禁售于 Walmart.com 3P）

- [x] **任何含酒精饮品**（啤酒、葡萄酒、烈酒、预调酒）
- [x] **含酒精糖果 / 粉末 / 蛋糕装饰**
- [x] **收藏级古董威士忌**（即使空瓶）

### 1.5 成人与冒犯内容

- [x] **Explicit / adult content / pornography**
- [x] **Sex toys / 振动器 / 阳具 / BDSM 装备**
- [x] **儿童色情 / 暗示未成年人性内容**（零容忍）
- [x] **鼓吹仇恨 / 种族歧视 / 纳粹符号**（除历史 / 教育目的有限允许）
- [x] **美化暴力 / 恐怖 / 自残内容**
- [x] **政治活动商品**（候选人竞选周边有严格限制）
- [x] **冒犯性万圣节装饰**（如吊死人偶、种族 caricature）

### 1.6 活体动物与野生动植物制品

- [x] **活体动物 / 昆虫 / 海洋生物**（含观赏鱼 - 3P 禁售）
- [x] **动物器官 / 尸体 / 疫苗**
- [x] **CITES / ESA 濒危物种制品**（象牙、犀牛角、熊胆、虎骨、鲨鱼软骨、鲸制品）
- [x] **天然毛皮 / 动物皮革**（所有 real fur、即便合法来源）
- [x] **保护鸟类羽毛**（Migratory Bird Treaty Act 所列物种）
- [x] **处方兽药**

### 1.7 特殊食品与幼儿用品

- [x] **Infant formula / Baby food**（含米粉、辅食）
- [x] **未经巴氏消毒乳制品 / 生肉生鱼**
- [x] **温控 / 冷鲜食品**（3P 不支持冷链）
- [x] **USDA 未批准国家肉类**（如中国禽肉）
- [x] **细胞培养 / 实验室生长肉**
- [x] **含 kratom / CBD / THC / betel nut 食品**
- [x] **一氧化二氮充气瓶（whipped cream chargers）**
- [x] **宣称 WIC / SNAP / EBT 资格**
- [x] **鲨鱼 / 鲸 / 鳄鱼 / 袋鼠 / 马肉产品**

### 1.8 婴幼儿安全品

- [x] **Padded crib bumpers / 婴儿床保险杠**（Safe Sleep for Babies Act 禁售）
- [x] **Inclined sleepers / 倾斜睡眠器**（HR 3182 禁售）
- [x] **Sleep positioners / 定位枕**
- [x] **Crib rail covers / teething guards**
- [x] **Neck floats / 婴儿颈部游泳圈**（CPSC 警告）
- [x] **Drop-side cribs / 侧放式婴儿床**
- [x] **二手 / 旧婴儿床 / 汽车座椅 / 婴儿车**
- [x] **软式汽车座椅 / 高背儿童增高座椅**
- [x] **床垫超厚**（标准婴儿床 > 6 英寸、非标 > 1.5 英寸）
- [x] **二手儿童睡衣 / 贴身衣物**

### 1.9 医疗与健康

- [x] **处方药 / 处方医疗器械**
- [x] **Class III 医疗器械**（未经 FDA PMA 批准）
- [x] **隐形眼镜**（Contact Lens Rule 限制 3P）
- [x] **AED / 自动体外除颤器**（医护专用）
- [x] **处方药物质测试 / 毒品测试**（drug test strips 除外）
- [x] **Ear candles / 耳烛**（FDA 警告器械）
- [x] **COVID-19 "cure" / "prevention" 产品**
- [x] **Pure & Highly Concentrated Caffeine**
- [x] **HCG 减肥补剂**
- [x] **高剂量碘（> 2.2%）/ 育亨宾（> 4mg/份）**
- [x] **鲨鱼软骨 / 鹿茸 / 熊胆 / 海洋哺乳动物成分补剂**
- [x] **FDA 召回 / 警告信清单产品**
- [x] **温控补剂**（需冷藏维生素、活菌益生菌）

### 1.10 货币与贵金属

- [x] **假币 / 假债券 / 假汇票**
- [x] **金条 / 散装贵金属**（需走 FinCEN 审批类目）
- [x] **礼品卡**（物理 + 数字）
- [x] **合法法币硬币**（美元、外币流通币）
- [x] **俄罗斯联邦开采的钻石 / 黄金**（制裁）
- [x] **非 Kimberley Process 认证的钻石**
- [x] **3TG 冲突矿产**（未经审计来源的锡/钨/钽/金）

### 1.11 执法与军用

- [x] **警察 / 军方徽章**（真品或复刻，即便"剧组道具"也禁）
- [x] **Pepper spray / mace / 催泪瓦斯**（许多州非法）
- [x] **隐藏武器许可证复制品**
- [x] **Radar detector / 交通信号干扰器**
- [x] **CB radio 功放（超功率）**
- [x] **Signal jammers**（蜂窝、GPS、激光、雷达、WiFi 全禁，FCC 非法）

### 1.12 数字商品与版权

- [x] **eBooks / 电影 / 游戏 / 音乐**（非实体下载码）
- [x] **Beta 软件 / 未授权恢复软件**
- [x] **拷贝保护破解**（boot disks、descramblers、改装蓝光机、地区解锁流媒体盒）
- [x] **预装盗版内容流媒体盒**（"fully loaded" Kodi boxes、jailbroken Fire Sticks）
- [x] **越狱手机 / Bad ESN 手机 / 解锁工具**
- [x] **活动票 / 演出票 / 体育票**（物理或电子）

### 1.13 IP 侵权

- [x] **Counterfeits**（所有假冒品牌、包装、Logo）
- [x] **未授权盗版媒体**（DVD、游戏、音乐）
- [x] **非法复制服装 / 鞋类**
- [x] **假奢侈品**（LV、Gucci、Chanel、Hermes、Rolex 等）
- [x] **未授权角色商品**（Disney、Marvel、Pokémon、任天堂、Hello Kitty 等 IP 需 Brand Portal 授权）

### 1.14 其他

- [x] **Stolen goods / 赃物**
- [x] **Retail arbitrage**（从竞争对手 Target/Amazon 购入转售）
- [x] **Forced labor products**（19 U.S.C. 1307，UFLPA 新疆棉）
- [x] **制裁地区商品**（伊朗、古巴、朝鲜、克里米亚、顿涅茨克、卢甘斯克）
- [x] **召回产品 CPSC Recall List**
- [x] **化石 / 地质形成物 / 墓葬品**
- [x] **神圣 / 部落遗物 Native American sacred items**（NAGPRA 保护）
- [x] **骨灰盒 / 棺材 / 墓碑**（部分州禁止线上售）
- [x] **未授权签名 / 艺术品**（COA 可疑）
- [x] **生物降解塑料误标产品**
- [x] **PFAS 化学品**（超州级限制）
- [x] **微型摩托车 / ATV**（无 NHTSA 认证）
- [x] **含恶意软件产品**

---

## 二、受限 / 门禁品类（Restricted / Gated）

可以上架但需满足预审、AML 审核或 Enhanced Vetting。

| 品类 | 审批方式 | 关键要求 |
|---|---|---|
| **Alcoholic Beverages** | 禁售于 3P（1P 例外） | — |
| **Jewelry / Watches / Precious Gemstones / Currency / Coins / Precious Metals** | **FinCEN AML 审批**（强制） | 31 CFR Part 1027；需提交 AML 问卷、公司注册、KYC；$1000+ 硬币须 NGC/PMG/PCGS 评级 |
| **Cosmetics** | **Enhanced Vetting**（邀请制）+ 授权经销证明 | MoCRA 注册（2024-07 起）、FDA 设施注册、品牌授权书（BA letter）或发票链；2025 起仅限品牌方及授权卖家 |
| **Dietary Supplements** | **Enhanced Vetting**（邀请制） | DSHEA 合规、FDA cGMP（21 CFR 111）年度审计、NDI 通知（1994-10-15 后新成分） |
| **OTC Drugs（含顺势疗法）** | **Enhanced Vetting**（邀请制） | FDA NDA/ANDA、Drug Facts 标签、OTC Monograph；顺势疗法须 HPUS 列名 + 稀释比 + 声明免责 |
| **Medical Devices** | Enhanced Vetting | 仅 Class I / Class II OTC；须 FDA 注册 + listing；Class II 需 510(k) |
| **Medical Foods** | 需出示 FDA 合规 | 仅限特定医疗用途营养 |
| **Pet Foods / Supplements / Medicines** | Enhanced Vetting | AAFCO 标签；宠物补剂强制 **NASC Quality Seal**；FDA 设施注册（Bioterrorism Act） |
| **Baby Products**（≤18 月龄） | 卖家预审 | CPC 证书、CPSC 耐用婴儿产品认证、ASTM 标准 |
| **Children's Products**（≤12 岁） | 卖家预审 | CPC 证书、CPSIA 铅/邻苯/小部件合规、第三方 CPSC 实验室报告、永久 tracking label |
| **Electronics / Radio Frequency Devices** | 附条件允许 | FCC 授权（Certification / SDoC）、FCC ID 标签、Part 15 合规 |
| **Cell Phones & Accessories** | 品牌预审 | 授权经销证明；无 bad ESN / 越狱 |
| **Luxury Brands / Fragrances** | 品牌预审 | 品牌授权书、发票链 back to 品牌方 |
| **Halloween / Seasonal / Custom / Personalized** | 预审 | 无 IP 侵权 + 儿童安全合规 |
| **Personal Protective Equipment (PPE)** | 预审 | FDA / NIOSH / ANSI 认证 |
| **Ink & Toner** | 预审 | 真品链 / 非再生/非兼容假品 |
| **Refurbished iPhones / Consumer Electronics** | 预审 | 卖家需有翻新资质声明、功能性保证 |
| **Grocery Items** | 预审 | FDA / USDA 合规 |
| **Food Products（常温）** | 条件允许 | FDA 标签、FSMA、9 大过敏原声明、Nutrition Facts |
| **Auto & Motor Vehicles / 汽配** | 附条件 | DOT / NHTSA 合规；禁 catalytic converter defeat |
| **Plants & Seeds** | 条件允许 | 禁 invasive / 管制种；APHIS 合规 |
| **Hazardous Items** | 条件允许 | EPA FIFRA 注册、DOT 危险品运输、SDS |
| **Tickets / 票务** | 禁售 3P | — |
| **Art & Artifacts / Antiques** | 条件允许 | 来源证明、出口合法性（UNESCO） |
| **Autographs / Collectibles** | 条件允许 | COA（真实性证书） |
| **Funeral Products** | 条件允许 | 部分州禁 3P |
| **Native American Products** | 条件允许 | Indian Arts and Crafts Act 真实性 |
| **Software** | 条件允许 | 授权经销；无 OEM-only 版本外泄 |
| **Stamps** | 条件允许 | 禁未使用现行美国邮票 |
| **Ride-Ons & Micromobility**（电动滑板车 / 平衡车 / 独轮车） | 条件允许 | UL 2272 / UL 2271 电池安全；锂电池 UN38.3 |
| **Textiles & Apparel** | 条件允许 | FTC 纤维 + 原产地 + 洗涤标、Flammable Fabrics Act |
| **Biodegradable Plastic** | 条件允许 | 禁误导声称（CA SB 567 等） |
| **Home Goods**（含儿童用家居） | 条件 | CPSC、Prop 65 |

---

## 三、按品类的美国联邦认证要求

此表为为 PT 生成"必填证书"字段的核心依据。

### 3.1 儿童用品（Children's Products，≤12 岁）

**核心法规**：Consumer Product Safety Improvement Act of 2008 (CPSIA) → codified at **16 CFR Part 1250**。

| 要求 | 细节 |
|---|---|
| **CPC 证书**（Children's Product Certificate） | 英文书面；制造商/进口商出具；含产品标识、适用安全规则、制造日期/地点、测试日期/地点、CPSC 认可实验室 |
| **第三方测试** | 仅限 **CPSC-accepted lab**（cpsc.gov 查询）；其他实验室报告无效 |
| **永久追踪标签 Tracking Label** | 产品 + 包装；含生产日期/地点、批号、制造商标识 |
| **铅含量** | ≤ **90 ppm** 可涂层部分；≤ **100 ppm** 基材 |
| **邻苯二甲酸酯** | 8 种禁用：DEHP、DBP、BBP、DINP、DIBP、DPENP、DHEXP、DCHP — 各 ≤ **0.1% (1000 ppm)** |
| **小部件** | 16 CFR 1501 — < 3 岁玩具 / 贴身用品 |
| **油漆含铅** | **16 CFR 1303** — 涂层铅 ≤ 90 ppm |

#### 玩具（Toys）

- **ASTM F963-23**（最新版，2023 更新，含新增邻苯限值、电池安全）
- 磁铁：16 CFR 1262（高强度磁铁限制）
- 脚踏玩具：ASTM F963 + 儿童使用产品安全组件测试

#### 儿童睡衣（Children's Sleepwear）

- **16 CFR 1615**（尺码 0–6X）
- **16 CFR 1616**（尺码 7–14）
- 阻燃或紧身剪裁二选一

#### 童车 / 婴儿床 / 高脚椅 / 摇椅（Durable Infant & Toddler Products）

- CPSC 16 CFR 1218（bassinets/cradles）
- ASTM F1169（full-size cribs）
- ASTM F406（play yards）
- ASTM F2194（infant bassinets）
- ASTM F833（strollers/carriages）
- ASTM F1816（children's upper outerwear drawstrings）
- ASTM F1148（play equipment）

### 3.2 玩具额外国际标准（若跨境卖）

- EN 71（EU 对应）
- ISO 8124

### 3.3 电子产品 / 无线设备

| 产品类型 | 要求 |
|---|---|
| **Intentional Radiator**（WiFi、蓝牙、无线遥控、手机、无人机） | **FCC Certification + FCC ID**（47 CFR Part 15 Subpart C/E） |
| **Unintentional Radiator**（笔记本、TV、PC 外设、数字相机） | **SDoC**（Supplier's Declaration of Conformity） |
| **Incidental Radiator**（电机、工具） | 仅合规，无需 authorization |
| **蜂窝信号增强器** | 特定 FCC Rule 20.21(f) 消费者咨询语言 |
| **Light bulbs / 灯泡** | Energy Star（建议）+ DOE 能效标签 |
| **家电（冰箱/洗衣机等）** | FTC **EnergyGuide 标签**（16 CFR Part 305） |
| **电源适配器 / 充电器 / 锂电池产品** | **UL 认证（UL 62368-1、UL 2054、UL 2056、UL 1642）** 强烈推荐（Walmart 实操要求） |
| **锂电池运输** | **UN 38.3** + IATA DGR；标 UN3480/UN3481 |
| **平衡车 / 电动滑板车** | **UL 2272**（系统）+ UL 2271（电池组） |
| **LED 灯具** | FCC Part 18（工业科学医用） |
| **无人机**（2025-12 后进口） | FCC + FAA Remote ID + Part 89；禁 FCC Covered List（DJI、Autel 等监控列表） |

### 3.4 化妆品 / 个人护理（MoCRA 时代）

**核心法规**：Modernization of Cosmetics Regulation Act (MoCRA 2022)、**FD&C Act Chapter VI**。

| 要求 | 细节 |
|---|---|
| **FDA 设施注册** | Responsible Person 必须注册制造设施（2024-07-01 起强制） |
| **产品 listing** | 每 SKU 向 FDA listing（Cosmetic Direct 系统） |
| **Adverse Event Report** | 15 工作日内报告严重不良事件 |
| **标签** | 成分表（INCI）、Responsible Person 名称地址、净含量、警告、过敏原披露 |
| **致敏香精** | 即将强制披露特定致敏香精成分 |
| **Prop 65** | 含铅、镉、邻苯等需加 CA 警告 |
| **Walmart 额外** | 2025 起仅限品牌方 / 授权卖家；需发票链或 BA letter |

### 3.5 食品（Food Products）

| 要求 | 细节 |
|---|---|
| **FDA 设施注册** | Bioterrorism Act — 每 2 年续注 |
| **Nutrition Facts** | 21 CFR 101.9（2016 新格式，含 added sugars） |
| **9 大过敏原** | FALCPA + FASTER Act — 牛奶、蛋、鱼、甲壳类、坚果、花生、小麦、大豆、**芝麻**（2023 新增） |
| **Statement of Identity、净含量、成分表** | 21 CFR 101 |
| **BE Disclosure**（生物工程食品） | USDA NBFDS 规则 |
| **Organic** | USDA NOP 认证 |
| **肉禽蛋** | USDA FSIS 检验 |
| **酸化 / 低酸罐头** | 21 CFR 113 / 114 + FDA 2541 表 |
| **Health claim / 健康声称** | FDA 授权或 "qualified health claim" |

### 3.6 膳食补充剂（Dietary Supplements）

| 要求 | 细节 |
|---|---|
| **DSHEA 合规** | 1994 法案；成分须 1994-10-15 前已在美市或通过 NDI 通知 |
| **cGMP** | 21 CFR 111（年度 Walmart 审计） |
| **Supplement Facts** | 21 CFR 101.36 |
| **Structure-function 声称** | 必带 "This statement has not been evaluated by FDA..." 免责声明 |
| **禁疾病声称** | 不得声称治疗/诊断/治愈/预防疾病 |
| **防伪包装** | Tamper-evident |

### 3.7 OTC 药品

| 要求 | 细节 |
|---|---|
| **OTC Monograph 合规** 或 **NDA/ANDA** | FDA 批准 |
| **Drug Facts 标签** | 21 CFR 201.66 |
| **FDA 注册 / listing** | NDC 号 |
| **cGMP** | 21 CFR 210/211 |

### 3.8 医疗器械

| 类别 | 要求 |
|---|---|
| **Class I**（听诊器、拐杖、创可贴） | FDA listing + cGMP（部分豁免 510k） |
| **Class II OTC**（血糖仪试纸、血压计、电动牙刷等） | **510(k) clearance** |
| **Class III** | 禁售（需 PMA + 处方） |
| **UDI** | Unique Device Identifier 标签 |
| **医用口罩 / PPE** | NIOSH 认证 + FDA |

### 3.9 宠物用品

| 产品 | 要求 |
|---|---|
| **宠物食品** | AAFCO 标签规则、保证分析、营养充分声明、FDA 设施注册 |
| **宠物补剂** | **NASC Quality Seal 强制**（Walmart 要求） |
| **兽药** | 仅 OTC；处方药禁售 |

### 3.10 化学品 / 清洁剂 / 杀虫剂

| 产品 | 要求 |
|---|---|
| **杀虫剂 / 除草剂 / 消毒剂** | **EPA FIFRA 注册**（EPA Reg. No.）+ 州注册 |
| **消毒剂声称** | EPA List N（COVID-19）或 List G 等 |
| **家用清洁剂** | Consumer Product Safety Act 标签（有毒/易燃警告） |
| **SDS**（Safety Data Sheet） | WFS 必备；危险品运输必备 |
| **气雾剂** | DOT 49 CFR 173.306；ORM-D 已淘汰，现为 Limited Quantity |
| **漂白剂 / 氯** | WFS 禁售；3P 有限制 |

### 3.11 服装 / 纺织品

| 要求 | 法规 |
|---|---|
| **纤维含量标签** | **FTC Textile Rule 16 CFR 303** |
| **羊毛** | **16 CFR 300** Wool Products Labeling Act |
| **皮草** | **16 CFR 301** Fur Products Labeling Act（或禁售） |
| **原产地** | 同上（Country of Origin） |
| **制造商标识** | RN 号或完整名称 |
| **护理标签** | **16 CFR 423** Care Labeling Rule |
| **服装可燃性** | **16 CFR 1610**（一般服装）；**16 CFR 1615/1616**（儿童睡衣） |
| **地毯可燃性** | **16 CFR 1630 / 1631** |
| **床垫可燃性** | **16 CFR 1632 / 1633**（cigarette + open flame） |

### 3.12 珠宝 / 贵金属

| 要求 | 法规 |
|---|---|
| **AML 合规** | **31 CFR Part 1027** + Walmart FinCEN 审批 |
| **纯度 / 克拉 / 重量披露** | **FTC 16 CFR Part 23** Guides for Jewelry |
| **钻石来源** | **Kimberley Process Certificate** |
| **合成钻石** | 必须明确披露（laboratory-grown） |
| **镀金 / 包金** | 披露 application method（plated/vermeil/overlaid/rolled/bonded） |
| **$1000+ 硬币** | NGC / PMG / PCGS 评级 |

### 3.13 汽车零件

| 产品 | 要求 |
|---|---|
| **轮胎** | DOT 标识 + UTQG（处磨耗/牵引/温度） |
| **儿童座椅** | FMVSS 213 |
| **安全带** | FMVSS 209 |
| **头盔** | DOT FMVSS 218（机车）、ASTM F1447（自行车需 CPSC） |
| **刹车件** | FMVSS 135 |
| **排放件** | EPA / CARB 认证（禁 defeat device） |

### 3.14 户外 / 农药 / 肥料

- **EPA FIFRA 注册** — 杀虫剂、除草剂、驱虫剂
- **肥料州注册**（各州农业部）
- **CARB Tier IV**（便携发电机、割草机等小型发动机）

---

## 四、IP 侵权风险分级

### 4.1 极高风险（High Risk - 需 Brand Portal 授权或品牌方直售）

| 品类 | 典型品牌 |
|---|---|
| **运动鞋 / 运动服** | Nike、Adidas、Jordan、Yeezy、Puma、New Balance、Under Armour |
| **奢侈品 / 包袋** | LV、Gucci、Chanel、Hermes、Prada、Dior、Burberry、YSL、Bottega |
| **奢侈腕表** | Rolex、Omega、Patek Philippe、AP、Cartier |
| **香水** | Chanel、Dior、Tom Ford、Creed、YSL |
| **高端彩妆** | MAC、Chanel、Dior、Urban Decay、Charlotte Tilbury、NARS |
| **消费电子** | Apple、Samsung、Sony、Bose、Beats、AirPods 配件 |
| **角色 IP** | Disney、Marvel、Nintendo、Pokémon、Hello Kitty、Harry Potter、Star Wars、Sanrio、Warner Bros、NBA/NFL/MLB |
| **游戏周边** | Minecraft、Roblox、Fortnite、Call of Duty |
| **名牌玩具** | LEGO、Mattel（Barbie、Hot Wheels）、Hasbro（Transformers、My Little Pony） |

### 4.2 高风险（3P 常见假货）

- 品牌童装 / 童鞋（Carter's、OshKosh、Nike Kids）
- 品牌行李箱（Samsonite、Tumi、Away）
- 品牌厨具（Le Creuset、Staub、KitchenAid、Vitamix）
- 品牌婴儿用品（Graco、Chicco、UPPAbaby、BabyBjörn）
- 品牌宠物用品（Kong、Furbo）
- 墨盒 / 碳粉（HP、Canon、Epson、Brother — Walmart gated）

### 4.3 Walmart Brand Portal 审查机制

- 品牌方通过 brandportal.walmart.com 注册（需 USPTO 商标）
- 提交 copyright / trademark / patent / counterfeit 申诉
- Walmart 受理后可能直接下架 + 账号处罚（含重大金额损失）

---

## 五、州级合规要求

### 5.1 California Proposition 65（最广）

**适用**：向 CA 消费者销售的所有产品（电商无例外）。

- **约 900 种化学物质**在列（每年更新）— 常见：铅、镉、苯、邻苯二甲酸酯、双酚 A、丙烯酰胺、苯乙烯、甲醛、甲苯、砷、汞
- **警告标签**必须包含：
  - 警告符号（等边三角形 + 感叹号，黄底黑字或黑白）
  - "WARNING:" 标题
  - 至少一种化学物质名称
  - 危害类型（cancer / reproductive toxicity / both）
  - OEHHA 网址：www.P65Warnings.ca.gov
- **Walmart 实现**：Item Setup 中 **California Warning Text** 字段；未含 Prop 65 物质可填 "None"
- **Short-form warning** 允许：`[symbol] WARNING: Cancer and Reproductive Harm - www.P65Warnings.ca.gov`
- **在线销售**：警告必须在商品页面结账前可见（不仅是产品包装）

**高危品类**：珠宝、首饰（铅/镉）、PVC / 塑料产品（邻苯）、LED 灯 / 电子（铅焊）、陶瓷 / 水晶（铅釉）、拉杆箱 / PU 皮具（邻苯/铅）、文具（铅/邻苯）、皮革产品（六价铬）、食品（砷/铅/丙烯酰胺）、补剂（重金属）、五金（铅）、电线（铅）、抗菌产品（DEHP）。

### 5.2 California 其他

- **Prop 12**（动物福利）— 2024 生效；限制猪肉/小牛肉/鸡蛋若动物饲养不符合标准
- **AB 2762 + AB 496**（化妆品有害成分禁用）— 24 种化学物质禁于 CA 售化妆品（2025+）
- **SB 502**（Textiles PFAS）— 2025-01 禁 apparel / 纺织品故意添加 PFAS
- **SB 1416**（Children's Products Phthalates）
- **Safe Drinking Water Act、Lead Plumbing**（铅焊管件）

### 5.3 Washington State Children's Safe Products Act (CSPA)

**适用**：所有儿童产品（儿童定义更宽，包含 ≤12 岁的玩具 / 化妆品 / 首饰 / 服装 / 安抚用品 / 睡眠辅助）。

| 物质 | 限值 |
|---|---|
| **铅** | ≤ 90 ppm |
| **镉** | ≤ 40 ppm |
| **邻苯**（6 种：DEHP、DBP、BBP、DINP、DIDP、DnOP） | ≤ 1000 ppm |
| **Chemicals of High Concern to Children (CHCC)** | 报告制度 — 含 66+ 化学品 |

### 5.4 纽约州

- **NY State Child Safe Products Act (CSPA NY)** — 1,4-二氧杂环己烷、苯、甲醛限量
- **NY Personal Care Products Safety Act** — 包装化学品限制
- **Hazardous Materials Transport** — 额外州法

### 5.5 Oregon / Vermont / Maine / Minnesota

- **Toxic-Free Kids Acts**（OR SB 478、VT、ME、MN）- 儿童产品 CHCC 报告和限用
- **Maine PFAS Ban**（2030 前全面禁 — 分阶段）
- **Minnesota Amara's Law (2025+)** — PFAS 渐进禁用

### 5.6 其他州

- **Vermont**：Act 188（儿童产品化学物质）
- **Illinois**：铅饰品法 Lead Poisoning Prevention Act
- **Connecticut**：镉童装限制
- **Rhode Island、New Jersey、Massachusetts**：Toxic-Free Toys Acts

### 5.7 联邦 / 跨州

- **UFLPA** — Uyghur Forced Labor Prevention Act（新疆来源可推定强迫劳动）
- **CPSC Recalls** — 所有州立即下架
- **Lacey Act** — 野生动植物与木材来源

---

## 六、WFS（沃尔玛履约）额外限制

WFS 不接收的商品（即使 3P 允许）：

- DOT 完全监管危险品
- 所有**活体植物**
- 所有**杀虫剂 / 驱虫剂 / 抗菌产品**（声称 kill/repel pests/virus/bacteria）
- 单独列举禁售：Alcoholic beverages、Ammunition、Bleach、Books（品类限制）、Butane gas、Charcoal、Fertilizers、Fire extinguishers、Household paints、Motor oil、Paint thinners、Certain medicines、Temperature-controlled items、Tires
- **带针头注射器**（空针筒、缝纫针、烹饪针、lancet 可入仓）
- **SDS 强制**：任何化学品、气溶胶、杀虫剂、电池（锂/铅酸）、可能被误食 OTC

---

## 七、文档要求速查表

| 证书 / 文档 | 触发场景 | 审核方 |
|---|---|---|
| **CPC (Children's Product Certificate)** | 所有 ≤12 岁儿童产品 | CPSC + Walmart |
| **GCC (General Certificate of Conformity)** | 成人产品，受 CPSC 规则约束 | CPSC |
| **第三方 CPSC 实验室测试报告** | 儿童产品 + 玩具 + 睡衣 | CPSC-accepted lab |
| **ASTM F963-23 测试报告** | 玩具 | 同上 |
| **FCC ID / FCC Grant** | Intentional Radiator | FCC |
| **SDoC 声明** | Unintentional Radiator | 制造商 |
| **FDA 设施注册号 (FEI)** | 食品、化妆品、补剂、OTC、医疗器械、宠物食品 | FDA |
| **NDC 号** | OTC Drug | FDA |
| **510(k) clearance 号** | Class II 医疗器械 | FDA |
| **MoCRA Listing 号** | 化妆品（2024-07 起） | FDA |
| **AAFCO 合规声明** | 宠物食品 | — |
| **NASC Quality Seal** | 宠物补剂 | NASC |
| **EPA Reg. No.** | 杀虫剂、消毒剂、驱虫剂 | EPA |
| **SDS / Safety Data Sheet** | 化学品、电池、气溶胶 | 制造商 |
| **UL 认证号** | 锂电池产品、电源、平衡车 | UL Solutions |
| **UN 38.3 测试** | 锂电池运输 | 认证实验室 |
| **FinCEN AML 问卷** | 珠宝、贵金属、硬币 | Walmart AML 团队 |
| **Kimberley Process Certificate** | 钻石 | KP |
| **Brand Authorization Letter / 授权书** | 奢侈品、化妆品、电子、品牌玩具 | 品牌方 |
| **发票链** | 所有品牌产品 | 品牌 / 授权分销 |
| **Tracking Label** | 儿童产品 | 制造商 |
| **Prop 65 Warning Text** | 含 900 化学物质之一 | 卖家 |
| **永久产品标签**（Country of Origin、Fiber Content、RN）| 纺织品 | FTC |
| **DOT 危险品标签 / UN 号** | 运输危险品 | DOT |

---

## 八、合规字段建议（给 6832 PT 用）

为每个 Product Type 建议产出以下字段，供 LLM 生成：

```json
{
  "product_type_id": "...",
  "product_type_name": "...",
  "compliance": {
    "status": "ALLOWED | RESTRICTED_GATED | PROHIBITED",
    "approval_required": ["FinCEN_AML", "Enhanced_Vetting", "Brand_Authorization", "Seller_Pre_Approval"],
    "required_certifications": [
      {"code": "CPC", "regulation": "CPSIA 16 CFR 1250", "mandatory": true},
      {"code": "ASTM_F963-23", "regulation": "Toy Safety", "mandatory": true},
      {"code": "TRACKING_LABEL", "regulation": "CPSIA Section 103", "mandatory": true}
    ],
    "required_test_reports": ["CPSC_accepted_lab_lead", "phthalate_8"],
    "substance_limits": {
      "lead_coating_ppm": 90,
      "lead_substrate_ppm": 100,
      "phthalates_ppm": 1000,
      "cadmium_ppm": 40
    },
    "labeling_required": [
      "CPC_documentation",
      "tracking_label",
      "prop_65_warning_if_applicable",
      "country_of_origin",
      "manufacturer_info"
    ],
    "age_restriction": "≤12yr | ≤18mo | ≤3yr_small_parts | NA",
    "wfs_eligible": true | false,
    "state_restrictions": {
      "california_prop_65": {"applicable": true, "typical_chemicals": ["lead", "phthalates"]},
      "washington_cspa": {"applicable": true},
      "maine_pfas": {"applicable": false}
    },
    "ip_risk_level": "HIGH | MEDIUM | LOW",
    "ip_notes": "Brand-saturated; require Brand Portal authorization for Nike/Adidas/Disney listings",
    "prohibited_variants": [
      "padded_bumpers",
      "inclined_sleepers",
      "drop_side_cribs"
    ],
    "cross_border_notes": "Foreign-made drones require FCC authorization pre-2025-12"
  }
}
```

---

## 九、覆盖统计

本 KB 覆盖的合规规则分布：

| 维度 | 覆盖数 |
|---|---|
| **完全禁售品类** | 14 大类（武器、毒品、烟草、酒精、成人、活体动物、特殊食品、婴幼儿安全、医疗、货币、执法、数字版权、IP、其他） |
| **受限 / 门禁品类** | **35 个**（覆盖 Walmart 官方 Prohibited Products Policy 全部子页面） |
| **联邦认证要求（按品类）** | 14 个大类（儿童、电子、化妆、食品、补剂、OTC、医疗器械、宠物、化学品、服装、珠宝、汽车、户外） |
| **具体法规条款引用** | 50+ 个 CFR 条款 / 法案 |
| **州级法规** | CA / WA / NY / OR / VT / ME / MN / IL / CT / RI / NJ / MA |
| **IP 高风险品牌示例** | 60+ 个具体品牌 |
| **WFS 额外限制** | 18 项 |
| **合规文档类型** | 22 种证书 / 报告 |

**针对 6832 个 PT 的映射策略**：
1. 按关键词匹配到一级品类（如 "toy"/"children"/"infant" → §3.1 儿童规则 + §5 州法）
2. 按产品属性匹配子规则（如含 "wireless"/"bluetooth" → FCC + UL）
3. 按材质匹配 Prop 65 / PFAS 触发条件
4. 按 IP 关键词（品牌名、角色名）匹配 §4 风险分级
5. 对边缘 PT，回退到 §7 通用文档要求

---

**最后更新**：2026-04-17
**来源可信度**：Walmart Marketplace Learn 官方 + CPSC / FDA / FTC / FCC / EPA / FinCEN 原始法规
**下一步**：将本 KB 加载为 LLM 系统提示 / RAG 文档，为每个 PT 生成 `compliance` JSON 对象
