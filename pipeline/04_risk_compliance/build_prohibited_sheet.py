#!/usr/bin/env python3
"""
解析 walmart_prohibited_detailed.md → 结构化 Excel 工作表

两个 Sheet:
  1. 沃尔玛禁止_政策总表 — 44 个类目的完整政策信息
  2. 沃尔玛禁止_中国卖家专项 — 中国卖家专项重点
"""
import re
import pandas as pd
from pathlib import Path

MD_PATH = Path("/Users/nextderboy/Projects/erpAPI/walmart_prohibited_detailed.md")


def parse_quick_index(md_text):
    """从快速索引表读取每个类目的总体状态 / 预审批 / 中国卖家风险 / URL"""
    # 匹配"快速索引"到"---"之间的内容
    m = re.search(r"## 快速索引\s*\n(.+?)(?=\n## )", md_text, re.DOTALL)
    if not m:
        return {}

    table_text = m.group(1)
    index = {}
    # 表行: | # | EN | CN | 状态 | 预审批 | 中国风险 | URL |
    for line in table_text.split("\n"):
        # 跳过非数据行
        if not line.startswith("|") or "---" in line or "类目" in line or "#" == line.strip().lstrip("|").strip()[:1]:
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 7:
            continue
        num, en, cn, status, preapproval, cn_risk, url_cell = cells[:7]
        if not num or num == "#":
            continue
        # 从 url 单元格提取 URL
        url_m = re.search(r"\((https?://[^\)]+)\)", url_cell)
        url = url_m.group(1) if url_m else ""
        index[num] = {
            "en": en,
            "cn": cn,
            "status": status,
            "preapproval": preapproval,
            "cn_risk": cn_risk,
            "url": url,
        }
    return index


def parse_detail_sections(md_text):
    """解析每个详细类目 section"""
    # 找到"## 一、详细禁售清单"到"## 二、"的内容
    start = md_text.find("## 一、详细禁售清单")
    end = md_text.find("## 二、")
    if start < 0 or end < 0:
        return {}

    detail = md_text[start:end]
    sections = {}
    # 切分 ### N. XXX 或 #### Na.
    parts = re.split(r"\n(?=###+\s+(?:\d+[a-z]?\.|★)\s)", detail)

    for part in parts:
        m = re.match(r"###+\s+(\d+[a-z]?|★)\.?\s*(.+?)\n", part)
        if not m:
            continue
        num = m.group(1)
        title = m.group(2).strip()

        # 提取各字段
        fields = {
            "url": "",
            "last_updated": "",
            "prohibited": "",
            "conditional": "",
            "preapproval_detail": "",
            "regulations": "",
            "china_note": "",
            "policy_full": "",   # 完整政策正文
        }

        # URL & last_updated 是单行
        url_m = re.search(r"\*\*URL\*\*[：:]\s*(\S+)", part)
        if url_m:
            fields["url"] = url_m.group(1)
        upd_m = re.search(r"\*\*最后更新\*\*[：:]\s*([^\n]+)", part)
        if upd_m:
            fields["last_updated"] = upd_m.group(1).strip()

        # 多行字段用正向查找（支持多别名）
        def grab(labels):
            """labels: list of alternate field names"""
            for label in labels:
                pattern = rf"\*\*{re.escape(label)}\*\*[：:]\s*\n?(.*?)(?=\n\*\*[^*\n]+\*\*[：:]|\Z)"
                mm = re.search(pattern, part, re.DOTALL)
                if mm:
                    raw = mm.group(1).strip()
                    cleaned = "\n".join(
                        re.sub(r"^\s*[-•]\s*", "• ", l).strip()
                        for l in raw.split("\n") if l.strip()
                    )
                    return cleaned
            return ""

        # 禁售子项 — 支持多种命名
        fields["prohibited"] = grab([
            "禁售子项", "禁售清单", "禁售项目", "禁售",
            "完全禁售", "不接受", "要求", "受限子项",
            "违禁子项", "限制项"
        ])
        fields["conditional"] = grab([
            "有条件允许", "附条件允许", "可售子项", "允许子项",
            "条件允许", "允许销售"
        ])
        fields["preapproval_detail"] = grab([
            "需预审批", "预审批", "审批要求", "预审批详情"
        ])
        fields["regulations"] = grab([
            "引用法规", "法规依据", "相关法规", "适用法规"
        ])
        fields["china_note"] = grab([
            "中国卖家特别说明", "中国卖家说明", "中国卖家注意",
            "对中国卖家", "中国卖家"
        ])

        # 完整政策正文 — 去掉 URL/最后更新/中国卖家说明之外的所有内容
        body_lines = []
        in_china_note = False
        for line in part.split("\n")[1:]:  # skip first title line
            if line.startswith("**URL**") or line.startswith("**最后更新**"):
                continue
            if re.match(r"\*\*中国卖家", line):
                in_china_note = True
                continue
            if in_china_note:
                # 中国卖家说明结束条件：遇到 --- 或空行后的新字段
                if line.strip() == "---":
                    in_china_note = False
                continue
            if line.strip() == "---":
                break
            body_lines.append(line)
        fields["policy_full"] = "\n".join(l for l in body_lines if l.strip()).strip()

        sections[num] = {
            "num": num,
            "title": title,
            **fields,
        }
    return sections


def main():
    md_text = MD_PATH.read_text(encoding="utf-8")
    print(f"加载 md: {len(md_text):,} 字符")

    index = parse_quick_index(md_text)
    print(f"快速索引: {len(index)} 行")

    details = parse_detail_sections(md_text)
    print(f"详细 section: {len(details)} 个")

    # 合并
    all_nums = set(index.keys()) | set(details.keys())
    rows = []

    def sort_key(n):
        if n == "★":
            return (99, 0)
        m = re.match(r"(\d+)([a-z]?)", n)
        if m:
            return (int(m.group(1)), m.group(2))
        return (100, n)

    for num in sorted(all_nums, key=sort_key):
        idx = index.get(num, {})
        det = details.get(num, {})

        # 标题用 detail 的更完整，退回 index
        if det.get("title"):
            full_title = det["title"]
        elif idx.get("en") or idx.get("cn"):
            full_title = f"{idx.get('en', '')}（{idx.get('cn', '')}）"
        else:
            full_title = ""

        rows.append({
            "序号": num,
            "类目 (英文)": idx.get("en", ""),
            "类目 (中文)": idx.get("cn", ""),
            "总体状态": idx.get("status", ""),
            "预审批要求": idx.get("preapproval", ""),
            "中国卖家风险": idx.get("cn_risk", ""),
            "禁售子项": det.get("prohibited", ""),
            "有条件允许": det.get("conditional", ""),
            "需预审批详情": det.get("preapproval_detail", ""),
            "引用法规": det.get("regulations", ""),
            "中国卖家特别说明": det.get("china_note", ""),
            "完整政策详情": det.get("policy_full", ""),
            "最后更新": det.get("last_updated", ""),
            "官方 URL": idx.get("url", det.get("url", "")),
        })

    df = pd.DataFrame(rows)

    # 统计
    print(f"\n数据质量:")
    for col in ["总体状态", "预审批要求", "中国卖家风险", "禁售子项", "中国卖家特别说明", "官方 URL"]:
        non_empty = (df[col].astype(str).str.strip() != "").sum()
        print(f"  {col}: {non_empty}/{len(df)}")

    # 2. 中国卖家专项
    china_start = md_text.find("## 二、中国卖家特殊限制")
    china_end = md_text.find("## 三、")
    china_md = md_text[china_start:china_end] if china_start >= 0 else ""

    china_rows = []
    subs = re.split(r"(?=^###\s+2\.\d+)", china_md, flags=re.MULTILINE)
    for sub in subs:
        m = re.match(r"###\s+(2\.\d+)\s+(.+?)\n(.*)", sub, re.DOTALL)
        if m:
            china_rows.append({
                "章节": m.group(1),
                "主题": m.group(2).strip(),
                "内容": m.group(3).strip()[:4000],
            })
    china_df = pd.DataFrame(china_rows)
    print(f"\n中国卖家专项: {len(china_df)} 行")

    # 3. 写独立 Excel
    path_standalone = "/Users/nextderboy/Downloads/Walmart_Prohibited_Policies.xlsx"
    with pd.ExcelWriter(path_standalone, engine="openpyxl") as w:
        df.to_excel(w, sheet_name="沃尔玛禁止_政策总表", index=False)
        china_df.to_excel(w, sheet_name="沃尔玛禁止_中国卖家专项", index=False)
    print(f"✓ 独立 Excel: {path_standalone}")

    # 4. 合并到 v13 (v12 + 两个新 Sheet)
    v12_path = "/Users/nextderboy/Downloads/Amazon_to_Walmart_Category_Mapping_v12.xlsx"
    v13_path = "/Users/nextderboy/Downloads/Amazon_to_Walmart_Category_Mapping_v13.xlsx"
    v12_dfs = pd.read_excel(v12_path, sheet_name=None)
    with pd.ExcelWriter(v13_path, engine="openpyxl") as w:
        for name, d in v12_dfs.items():
            d.to_excel(w, sheet_name=name, index=False)
        df.to_excel(w, sheet_name="沃尔玛禁止_政策总表", index=False)
        china_df.to_excel(w, sheet_name="沃尔玛禁止_中国卖家专项", index=False)
    print(f"✓ v13 Excel: {v13_path}")


if __name__ == "__main__":
    main()
