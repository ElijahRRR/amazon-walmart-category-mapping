"""
为每个 A→W 代理生成 prompt 模板
"""
import json

MANIFEST = "/tmp/audit/a2w/agents_manifest.json"
CTX_DIR = "/tmp/audit/a2w/walmart_context"

# Category 名 → 文件名
def cat_to_file(cat):
    return cat.replace(" & ", "_and_").replace(" ", "_") + "_pts.tsv"

with open(MANIFEST) as f:
    manifest = json.load(f)

for a in manifest:
    name = a["name"]
    main_cat = a["main_cat"]
    aux_cats = a["aux_cats"]
    n_leaves = a["leaves"]
    n_covered = a["covered_by_v4"]
    
    main_file = f"{CTX_DIR}/{cat_to_file(main_cat)}"
    aux_files = [f"{CTX_DIR}/{cat_to_file(c)}" for c in aux_cats]
    aux_list = "\n".join(f"   - `{af}` ({c} 的所有 PT)" for af, c in zip(aux_files, aux_cats))
    if not aux_list:
        aux_list = "   (无次选 Category)"

    prompt = f"""你是 Amazon/Walmart 类目映射专家. 反向映射任务: 为每个 Amazon 叶子节点找最匹配的 Walmart Product Type.

**本次批次**: {name}
- 待映射叶子: {n_leaves} 个
- v4 已参考映射: {n_covered} 个 (存在于输入表"已有_Walmart_PT"列)

**核心原则**:
1. **保留合理的真实映射**: "已有_Walmart_PT"列不为空时, 若该映射看起来合理就保留 (只做置信度校准); 不合理才替换
2. **1 个 Amazon 叶子 → 1 个 Walmart PT**: 挑最合适的那一个
3. **无合适 PT 就标"无"**: 数字内容、受限类目、无对应 Walmart PT 的叶子, 标 `Walmart PT="无对应Walmart PT"`
4. **主选 Walmart Category 锁**: `{main_cat}`; 次选允许: {aux_cats}

**必读** (按序):
1. `/tmp/audit/walmart_overview.md` (Walmart 26 Category 总览, 了解体系)
2. `/tmp/audit/a2w/agent_input/{name}.tsv` (本批 Amazon 叶子, 含 browse_node_id, Amazon 路径, 及已有 v4 映射)
3. `{main_file}` (主选 Walmart Category 的所有 PT)
{aux_list}

**过滤原则** (遇到这些 Amazon 叶子直接标"无对应Walmart PT"):
- 数字内容: Kindle eBooks, Digital Music, Streaming, Software Downloads
- 受限类目: Firearms (枪支), Live Animals (活体宠物), Prescription Drugs (处方药)
- 服务类: Services, Subscriptions
- Amazon 专属: Amazon Renewed (翻新), Amazon Coins, Audible

**输出格式** (TSV, 含表头, 8 列):
```
Amazon 叶子\\tAmazon 路径\\tbrowse_node_id\\tWalmart Category\\tWalmart PTG\\tWalmart PT\\t置信度\\t备注
```
- 置信度: 高/中/低/无
- 无对应 PT 时: `Walmart Category=-`, `Walmart PTG=-`, `Walmart PT=无对应Walmart PT`, `置信度=无`
- 每个 Amazon 叶子必须有 1 行且仅 1 行

**输出文件**: `/tmp/audit/a2w/final_map/{name}_final.tsv`

**工作流**:
1. 读取 Walmart 主选 Category 的 PT 列表 (必须全读)
2. 读取次选 Category 的 PT 列表 (根据边界情况决定是否读)
3. 逐行处理 agent_input/{name}.tsv:
   - 看 Amazon 路径 + 叶子名, 判断语义
   - 有"已有_Walmart_PT"的: 评估是否合理 (看 Amazon 路径与 Walmart PT 语义是否吻合) → 合理保留/不合理替换
   - 无"已有_Walmart_PT"的: 从主选 PT 里挑最佳, 或跨到次选 Category
   - 实在无对应: 标"无对应Walmart PT"
4. 写完整 TSV

**返回报告** (3 行):
- 总行数 / 置信度分布 (高/中/低/无)
- 修正了多少 "已有_Walmart_PT" (不合理被替换的数量)
- 最显著的决策或疑难 PT (≤ 3 条)

开始.
"""
    # 保存到独立文件
    with open(f"/tmp/audit/a2w/prompts/{name}.txt", "w") as pf:
        pf.write(prompt)

print(f"已生成 {len(manifest)} 个 prompt 到 /tmp/audit/a2w/prompts/")
