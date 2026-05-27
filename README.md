# Amazon → Walmart 类目映射系统

> **当前最新版本：v5.5**（15,770 个 Amazon 叶子 → Walmart Product Type，已同步到飞书）
> **同步表格**：[飞书 mapping_detail](https://my.feishu.cn/sheets/Gx9HsYEO6hA7cMtK28acVuzonwc)
> **最近更新**：2026-05-26 · 最近一次完整流程跑通：2026-04-27

## 📦 功能特性

- 把 Amazon 类目体系（约 15,770 个叶子节点）映射到 Walmart 的 Product Type（约 7,000 个 PT），辅助店铺上架时选择正确 PT。
- 为每个 PT 标注：中国卖家是否可做（基于 BIZ-CN 真实失败数据）、品牌锁定 / 受限审批 / 知产风险等、必需认证（基于 PT 模板字段 + 合规知识库）。
- 提供 5 维度风险模型（中国卖家禁售 / 品牌锁定 / 禁售高发 / 受限需审批 / 知产高危）与错误码分类（A-Z 13 列）。
- 全量同步到飞书 6 张 sheet（映射明细、沃尔玛类目、沃尔玛禁止、PT 上传模板、错误统计、每日问题商品）。

## 📁 目录结构

| 目录 | 用途 |
|------|------|
| **`active/`** | 长期活跃脚本（新 spec 来时要重跑的）|
| **`pipeline/`** | 完整流程脚本，按 5 个阶段编号 |
| **`data/`** | 当前最新数据（v5.5 + PT 模板 + 风险表）|
| **`archive_data/`** | 历史版本数据（v4/v5.4，回滚保险）|
| **`intermediate/`** | 流程中间产物（可由 pipeline 重建）|
| **`legacy/`** | v8-v11 早期生成器（已被 v5 全面取代）|
| **`tools/`** | 一次性查询工具 |

---

## 🏆 当前状态（v5.5）

```
总叶子数:     15,770
覆盖 PT 数:    ~4,860 个
置信度分布:
  高: 12,915 (81.9%)
  中:  1,568 (10.0%)
  低:    592 (3.8%)
  无:    695 (4.4%)  ← 无对应 Walmart PT

风险标签 PT:
  中国卖家禁售: 55 个 PT（已写飞书"中国卖家可做=否（上架记录回测）"）
  品牌锁定:    22 个 PT
  禁售高发:    47 个 PT
  受限需审批:  22 个 PT
  知产高危:    19 个 PT
```

---

## 📦 飞书同步目标

| Sheet | ID | 用途 | 行数 |
|---|---|---|---|
| **沃尔玛类目** | `0bdc8b` | PT 级别 + 合规字段 + 风险标签 | 7,008 |
| **映射明细** | `2p5sL6` | Amazon 叶子 → Walmart PT | 15,770 |
| **沃尔玛禁止** | `OJSrkV` | 37 条政策清单（含 BIZ-CN）| 38 |
| **PT上传模板_汇总** | `3b5Gpy` | 每个 PT 的字段清单 | 6,951 |
| **错误统计** | `aCz4c` | 数据源：店铺错误日志 PT 维度 | 4,499 |
| **每日问题商品** | 多个 | 数据源：原始错误记录 | 17 万 |

Spreadsheet token: `Gx9HsYEO6hA7cMtK28acVuzonwc`

---

## 🔄 运行原理

完整流程分为 5 个阶段（与 `pipeline/01_*` ~ `pipeline/05_*` 一一对应）：

```
阶段 0 Amazon 类目准备       → 15,770 叶子
   ↓
阶段 1 A→W 初始映射          → mapping_detail_v5.xlsx
   ↓
阶段 2 v5 迭代审核（v5.1~v5.5）→ 高置信度 73% → 82%
   ↓
阶段 3 风险 / 合规标签        → 5 维度风险 + 必需认证
   ↓
阶段 4 飞书同步               → 6 张 sheet 全量更新
```

### 阶段 0：Amazon 类目准备 (`pipeline/01_amazon_taxonomy/`)

| 脚本 | 输入 | 输出 |
|---|---|---|
| `crawl_amazon_taxonomy.py` | amazon.com 页面 | 原始抓取数据 |
| `extract_amazon_taxonomy.py` | 抓取结果 | 提取叶子节点 |
| `build_amazon_taxonomy_final.py` | 叶子节点 | 15,770 个最终叶子（含 browse_node_id, L1-Ln 路径）|

**何时重跑：** Amazon 大改类目（约每年 1-2 次），或新增类目子树时。

---

### 阶段 1：A→W 初始映射 (`pipeline/02_a2w_mapping/`)

| 脚本 | 输入 | 输出 |
|---|---|---|
| `prepare_a2w_inputs.py` | 15,770 叶子 + v4 历史映射 | 40 批 TSV 输入（按 L1 分类）|
| `gen_a2w_prompts.py` | 40 批输入 + Walmart PT 列表 | 40 个 prompt 模板 |
| `merge_a2w_to_v5.py` | 40 个子代理输出 TSV | `mapping_detail_v5.xlsx` |

**流程：** 把 15,770 叶子按 Amazon L1 分成 40 批 → 分发 40 个 sonnet 子代理并行映射 → 合并输出。

**何时重跑：**
- 阶段 0 重跑后（新叶子加入）
- Walmart 大改 spec 后（PT 池变了）

---

### 阶段 2：v5 迭代审核 (`pipeline/03_v5_iterations/`)

**严格按顺序执行**（每一步基于上一步结果）：

| # | 脚本 | 输入 → 输出 | 作用 |
|---|---|---|---|
| 1 | `apply_recheck_to_v5.py` | v5 → **v5.1** | 中档全量复检（26 子代理）|
| 2 | `apply_fine_recheck_to_v5.1.py` | v5.1 → **v5.2** | 高档精检（17 子代理，800 条抽样）|
| 3 | `apply_new_pts_to_v5.3.py` | v5.2 → **v5.3** | 新 spec 增加的 PT 升级（如 Catalytic Converters）|
| 4 | `apply_remap_to_v5.4.py` | v5.3 → **v5.4** | 沃尔玛类目权威表对齐（剔除无效 PT）|
| 5 | `apply_audit_to_v5.5.py` | v5.4 → **v5.5** | 中档二次审核（26 子代理，3,057 条）|

**结果：** 高置信度从 73% 提升到 82%，全部 PT 对齐沃尔玛类目权威表。

**何时重跑：**
- v5 重新生成后必须全部走一遍
- 沃尔玛类目结构变更后（重跑步骤 4 即可）

---

### 阶段 3：风险 / 合规标签 (`pipeline/04_risk_compliance/`)

| 脚本 | 数据源 | 输出位置 |
|---|---|---|
| `apply_risk_to_walmart_categories.py` | 错误统计 + BIZ-CN 命中表 | 飞书"沃尔玛类目" D/E/G 列 |
| `add_ts_audit_warnings.py` | PT 模板 required_fields + 关键词 | 沃尔玛类目"特殊备注" |
| `compliance_enrichment.py` | `walmart_compliance_kb.md` + LLM | "销售资质 / 必需认证 / IP风险 / 合规说明" |
| `apply_cpc_certifications.py` | 儿童 / 婴幼儿类目 + CPSC 知识库 | 沃尔玛类目"必需认证"补充 CPC |
| `build_prohibited_sheet.py` | Walmart 官方 Prohibited Policy | 飞书"沃尔玛禁止"sheet |
| `build_review_queue.py` | 复检需求 | 飞书"待人工复核"sheet |

**5 维度风险模型**（详见 `intermediate/pt_5_dimensions.xlsx`）：

| 维度 | 判定 | PT 数 | 处理 |
|---|---|---|---|
| 🇨🇳 中国卖家禁售 | BIZ-CN ≥ 5 | 55 | 中国卖家可做="否（上架记录回测，BIZ-CN触发X次）" |
| 🔐 品牌锁定 | (C品牌-BIZ-CN)/(非过期-BIZ-CN) ≥ 50% | 22 | 准入状态="禁售"，特殊备注追加 🚫品牌锁定(N) |
| 🚫 禁售高发 | B禁售 ≥ 20 且占非过期 ≥ 70% | 47 | 同上，🚫禁售高发(N) |
| ⚖️ 受限需审批 | F限类 ≥ 5 且占非过期 ≥ 30% | 22 | 同上，🚫受限需审批(N) |
| ©️ 知产高危 | E知产 ≥ 10 且占非过期 ≥ 50% | 19 | 同上，🚫知产高危(N) |

**何时重跑：**
- 每月 / 每季度（错误日志累积新 BIZ-CN 数据）
- 飞书"错误商品记录"sheet 更新后

---

### 阶段 4：飞书同步 (`pipeline/05_feishu_sync/` + `active/sync_v5.5_to_feishu.py`)

| 脚本 | 同步内容 | 目标 sheet |
|---|---|---|
| `active/sync_v5.5_to_feishu.py` | mapping_detail_v5.5 全量 | 映射明细 (2p5sL6) |
| `integrate_templates_to_feishu.py` | PT 模板 / 字段清单 | PT上传模板_汇总 (3b5Gpy) |
| (内嵌于 `apply_risk_to_walmart_categories.py`) | 风险标签 | 沃尔玛类目 (0bdc8b) |

**何时重跑：**
- v5.5 → v5.x 升级后
- 风险标签更新后

---

## 🔧 长期活跃脚本（`active/`）

| 脚本 | 何时执行 |
|---|---|
| `extract_pt_templates.py` | 新 Walmart spec 发布时（约每 1-2 个月）|
| `sync_v5.5_to_feishu.py` | v5.x 数据更新后；模板，下次升级请复制改名为 `sync_v5.6_to_feishu.py` |
| `walmart_compliance_kb.md` | 美国法规变化时（不是脚本，是知识库文档）|

---

## 📚 数据文件 (`data/`)

| 文件 | 内容 |
|---|---|
| `mapping_detail_v5.5.xlsx` | **主映射表**（15,770 行 × 11 列）|
| `PT风险5维度.xlsx` | 5 维度风险表（5 个 sheet）|
| `pt_templates_summary.xlsx` | 6,951 个 PT 的必填字段汇总 |
| `pt_templates_all_fields.xlsx` | 全字段明细（384,826 行）|
| `pt_templates_full.json` | PT 完整模板（292 MB，程序读取用）|

## 📚 历史数据 (`archive_data/`)

| 文件 | 用途 |
|---|---|
| `mapping_detail_v4.xlsx` | v4 W→A 方向（参考 + 回滚保险）|
| `mapping_detail_v5.4.xlsx` | v5.4（v5.5 前一稳定版回滚保险）|
| `pt_templates_20260114/` | 旧 spec (5.0.20260114) PT 模板 |

## 🔬 流程中间数据 (`intermediate/`)

由 pipeline 脚本生成，可重建：

| 文件/目录 | 由谁生成 | 用途 |
|---|---|---|
| `walmart_cat_full.tsv` | 从飞书"沃尔玛类目"读出 | 7,008 PT 权威清单 |
| `biz_cn/` | `apply_risk_to_walmart_categories.py` | BIZ-CN 跨 15 天聚合 |
| `pt_diff/` | `apply_remap_to_v5.4.py` | v5.3 → v5.4 重映射记录 |
| `recheck_v54/` | `apply_audit_to_v5.5.py` | v5.5 审核（26 批输入输出）|
| `pt_5_dimensions.xlsx` | risk 计算 | 5 维度风险表 |
| `err_stats.csv` | 从飞书"错误统计"读出 | PT × 错误码 |

**注：** 这些文件丢了不要紧，对应脚本会重建。但完整的 `recheck_v54/output/` 26 个 TSV 重建成本约 1-2 小时（要重跑 26 个子代理）。

---

## 🏚 旧版本（`legacy/`）

`generate_mapping_v8.py / v10.py / v11.py` + `llm_enhance_mapping.py`

这些是 v5 体系之前的版本（v8 引入 Amazon 数据匹配，v10/11 是迭代版）。**完全被 v5 取代**，仅保留作历史参考。

---

## 🛠 工具 (`tools/`)

`walmart_category_lookup.py`：给定一个 ASIN + Amazon 类目路径，查询匹配的 Walmart PT。早期用过几次，现在用映射表 left join 更方便。

---

## 🔑 关键概念

### 错误码（错误统计 sheet 的 13 列）

| 代码 | 名称 | 关键词 | 风险维度归属 |
|------|------|--------|------|
| A | 过期 | End Date has passed | 不算类目风险 |
| B | 禁售 | Prohibited Product Policy | 禁售高发 |
| C | 品牌 | partnered with select brands | 品牌锁定 / 中国卖家禁售 |
| D | 价格 | price gouging | 价格管制 |
| E | 知产 | Intellectual Property | 知产高危 |
| F | 限类 | restricted to certain sellers | 受限需审批 |
| G | 药品 | Drugs | 受限需审批 |
| H | 信息 | Tax / No price | 卖家端问题 |
| I | 内容 | content standards | 卖家端问题 |
| J | 特殊 | Preorder / Restored | 卖家端问题 |
| K | 审查 | flagged by internal team | 禁售高发 |
| L | 系统 | internal error | 不算类目风险 |
| Z | 其他 | (兜底) | 不算类目风险 |

### BIZ-CN（中国卖家禁售铁证）

错误文本：`"This item is prohibited due to a Walmart Policy. For more details, create a case for Partner Support and include the code BIZ-CN."`

**BIZ-CN 是 Walmart 唯一明确标注"中国卖家专属禁售"的错误码**，分类时被关键词匹配归到了 C品牌列，但实际是独立维度。

15 天累计 2,353 次 BIZ-CN 触发，涉及 107 个 PT。

### 沃尔玛类目权威表

`intermediate/walmart_cat_full.tsv`（7,008 行）是从飞书"沃尔玛类目" sheet 读出的 `Category > PTG > PT` 三级权威表。**所有映射的 PT 必须存在于此表**（v5.4 已对齐）。

注意：飞书表 7,008 PT 比 Walmart 新 spec 的 6,951 PT 多 57 个——可能是历史遗留 PT 或不同来源的 PT 体系。

---

## 🚀 使用方法

### 用 v5.5 查"某 Amazon 叶子该映射到哪个 Walmart PT？"
直接打开 `data/mapping_detail_v5.5.xlsx`，按 `Amazon 叶子` 或 `browse_node_id` 筛选；或在飞书 [mapping_detail](https://my.feishu.cn/sheets/Gx9HsYEO6hA7cMtK28acVuzonwc) sheet 在线查询。

### 飞书更新错误数据后，重新刷新风险标签
```bash
cd 类目映射/
python3 pipeline/04_risk_compliance/apply_risk_to_walmart_categories.py
```

### 出了新 Walmart spec
```bash
# 1. 把 zip 解压到 walmart_official_specs/MPSetup/
# 2. 重新提取 PT 模板
python3 active/extract_pt_templates.py
# 3. 找 PT 差异
python3 pipeline/03_v5_iterations/apply_new_pts_to_v5.3.py  # 复制改名为 v5.6
# 4. 重新对齐 + 同步
python3 active/sync_v5.5_to_feishu.py  # 改成新版本号
```

### 误删 v5.5？
从 `archive_data/mapping_detail_v5.4.xlsx` 回滚 + 重跑 `pipeline/03_v5_iterations/apply_audit_to_v5.5.py`。

---

## 💾 数据存储

| 类型 | 位置 | 说明 |
|---|---|---|
| **当前数据** | `data/mapping_detail_v5.5.xlsx` 等 5 个文件 | v5.5 主映射表 + PT 风险表 + PT 模板（详见上文"数据文件"章节）|
| **历史版本** | `archive_data/` | `mapping_detail_v4.xlsx`、`mapping_detail_v5.4.xlsx`、`pt_templates_20260114/` |
| **中间产物** | `intermediate/` | 由 pipeline 重建（biz_cn / pt_diff / recheck_v54 / err_stats 等）|
| **飞书 sheet** | spreadsheet token `Gx9HsYEO6hA7cMtK28acVuzonwc` | 6 张 sheet 详见上方"飞书同步目标"|

## 🔗 外部依赖

| 依赖 | 用途 | 备注 |
|---|---|---|
| 飞书电子表格（lark-cli） | 同步映射明细 / 风险标签 / 错误统计 | Bot 身份永久授权，详见根 `CLAUDE.md` |
| Walmart 官方 spec (MPSetup) | PT 模板与字段抽取 | 解压到 `walmart_official_specs/MPSetup/` |
| Walmart 类目权威表（飞书"沃尔玛类目"sheet） | PT 池对齐基准（7,008 PT） | v5.4 对齐基准，落地为 `intermediate/walmart_cat_full.tsv` |
| Amazon 类目抓取数据 | 阶段 0 输入 | 由 `crawl_amazon_taxonomy.py` 抓取 |
| LLM 子代理（Sonnet） | 阶段 1 映射 + 阶段 2 复检 + 合规增强 | 40 / 26 / 17 个并行子代理 |
| `walmart_compliance_kb.md` | 合规知识库 | `active/walmart_compliance_kb.md`，美国法规变化时人工更新 |

## ⚠️ 注意事项

1. **阶段 2 五个 v5 迭代脚本必须严格顺序执行**（v5 → v5.1 → v5.2 → v5.3 → v5.4 → v5.5），跳步会导致结果错乱。
2. **飞书 7,008 PT vs Walmart 新 spec 6,951 PT**：飞书表多 57 个（历史遗留 / 不同来源），所有映射 PT 必须命中飞书表（v5.4 已对齐）。
3. **BIZ-CN 是唯一明确的"中国卖家专属禁售"信号**，独立于 C 品牌维度处理，已写入"中国卖家可做=否"。
4. **`pt_templates_full.json` 体积 292 MB**，仅程序读取用，不要 Read 全量。
5. **legacy/ 已被 v5 取代**，仅保留历史参考，新代码勿调用。
6. **当前目录未纳入 git 追踪**（工作目录），所有数据变更只能通过文件备份 + 飞书版本来回溯，重要中间结果保留在 `archive_data/`。
7. **风险标签每月 / 每季度刷新一次**，飞书"错误商品记录"sheet 更新后需重跑 `apply_risk_to_walmart_categories.py`。

---

## 📝 变更记录

| 日期 | 内容 |
|---|---|
| 2026-05-26 | 按统一规范微调 README：补充"功能特性 / 数据存储 / 外部依赖 / 注意事项 / 变更记录"章节，补 `apply_cpc_certifications.py`，保留原"目录速查表 / 5 阶段流程 / BIZ-CN / 错误码"等优秀章节 |
| 2026-04-27 | v5.5 同步完成，最近一次完整流程跑通；高置信度 73% → 82% |
| 2026-04-xx | v5.4 → v5.5：`apply_audit_to_v5.5.py` 中档二次审核（26 子代理，3,057 条）|
| 2026-04-xx | v5.3 → v5.4：`apply_remap_to_v5.4.py` 沃尔玛类目权威表对齐，剔除无效 PT |
| 2026-04-xx | v5.2 → v5.3：`apply_new_pts_to_v5.3.py` 新 spec 增加 PT 升级（如 Catalytic Converters）|
| 2026-04-xx | v5.1 → v5.2：`apply_fine_recheck_to_v5.1.py` 高档精检（17 子代理，800 条抽样）|
| 2026-04-xx | v5 → v5.1：`apply_recheck_to_v5.py` 中档全量复检（26 子代理）|
| 2026-04-xx | v5 初版：`merge_a2w_to_v5.py` 合并 40 子代理输出 |
| pre-v5 | v8 / v10 / v11（`legacy/`）早期生成器，已被 v5 全面取代 |
| v4 | W→A 方向历史映射，保留在 `archive_data/mapping_detail_v4.xlsx` 作回滚保险 |

---

## 📞 联系上下文

本系统是为内部 Walmart ERP（中国卖家）服务的。所有"中国卖家禁售"判定基于**真实店铺失败数据**，不是推断。

最近一次完整流程跑通：**2026-04-27**（v5.5 同步完成）。
