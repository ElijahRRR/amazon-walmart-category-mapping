#!/usr/bin/env python3
"""
从 Walmart 官方 MPSetup JSON Schema 中提取 6942 个 PT 的上传模板
=================================================================

输出两个文件:
  1. pt_templates.json       — 每个 PT 的完整字段定义 (字段名 + 类型 + 必填 + 枚举值)
  2. pt_template_summary.csv — 汇总: PT 名 / 总字段数 / 必填数 / 核心字段列表
  3. 每个 PT 单独的模板 CSV (可选，放在 pt_templates_csv/ 目录下)
"""
import json
import csv
from pathlib import Path
import pandas as pd

SPEC_PATH = "/Users/nextderboy/Projects/erpAPI/walmart_official_specs/MPSetup/5.0.20260304-22_45_32-api_MP_ITEM_0_0_en.json"
OUTPUT_DIR = Path("/Users/nextderboy/Downloads/pt_templates")
OUTPUT_DIR.mkdir(exist_ok=True)


def unpack_schema(schema, max_depth=3, depth=0):
    """把一个字段 schema 压缩成易读的描述"""
    if not isinstance(schema, dict):
        return str(schema)[:100]

    # 处理 $ref / allOf / oneOf / anyOf
    if "$ref" in schema:
        return f"ref → {schema['$ref'].split('/')[-1]}"

    info = {}
    info["type"] = schema.get("type", "")
    if "description" in schema:
        info["desc"] = schema["description"][:200]
    if "title" in schema:
        info["title"] = schema["title"][:100]
    if "enum" in schema:
        enum_list = schema["enum"]
        info["enum"] = enum_list[:20]
        if len(enum_list) > 20:
            info["enum_total"] = len(enum_list)
    if "minimum" in schema or "maximum" in schema:
        info["range"] = [schema.get("minimum"), schema.get("maximum")]
    if "minLength" in schema or "maxLength" in schema:
        info["length"] = [schema.get("minLength"), schema.get("maxLength")]
    if "pattern" in schema:
        info["pattern"] = schema["pattern"][:80]
    if "format" in schema:
        info["format"] = schema["format"]
    if "examples" in schema:
        info["example"] = str(schema["examples"])[:80]

    # 处理数组
    if schema.get("type") == "array" and "items" in schema:
        items = schema["items"]
        if isinstance(items, dict):
            info["item_type"] = items.get("type", "")
            if "enum" in items:
                info["item_enum"] = items["enum"][:10]

    # 处理 allOf (合并多个约束)
    if "allOf" in schema and depth < max_depth:
        info["allOf"] = [unpack_schema(s, max_depth, depth+1) for s in schema["allOf"][:3]]

    return info


def extract_pt_template(pt_name, pt_schema):
    """提取单个 PT 的完整模板"""
    properties = pt_schema.get("properties", {})
    required = set(pt_schema.get("required", []))

    fields = []
    for field_name, field_schema in properties.items():
        is_required = field_name in required
        detail = unpack_schema(field_schema)
        fields.append({
            "field": field_name,
            "required": is_required,
            "type": detail.get("type", "") if isinstance(detail, dict) else "",
            "desc": detail.get("desc", "") if isinstance(detail, dict) else "",
            "enum": detail.get("enum", "") if isinstance(detail, dict) else "",
            "enum_total": detail.get("enum_total", ""),
            "detail": detail,
        })

    # 排序: 必填优先
    fields.sort(key=lambda x: (not x["required"], x["field"]))

    return {
        "pt": pt_name,
        "total_fields": len(fields),
        "required_count": len(required),
        "required_fields": list(required),
        "fields": fields,
    }


def main():
    print(f"加载 Walmart MPSetup spec: {SPEC_PATH}")
    with open(SPEC_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    pt_defs = data["properties"]["MPItem"]["items"]["properties"]["Visible"]["properties"]
    print(f"✓ 发现 {len(pt_defs)} 个 PT spec")

    # 提取所有模板
    templates = {}
    for pt_name, pt_schema in pt_defs.items():
        templates[pt_name] = extract_pt_template(pt_name, pt_schema)

    # 1. 总模板 JSON (完整)
    out_json = OUTPUT_DIR / "pt_templates_full.json"
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(templates, f, ensure_ascii=False, indent=2)
    print(f"✓ 完整 JSON: {out_json} ({out_json.stat().st_size / 1024 / 1024:.1f} MB)")

    # 2. 汇总表 (PT 级别)
    summary_rows = []
    for pt, t in templates.items():
        summary_rows.append({
            "Walmart Product Type": pt,
            "字段总数": t["total_fields"],
            "必填字段数": t["required_count"],
            "必填字段清单": " | ".join(t["required_fields"][:20]) + (f"...(+{len(t['required_fields'])-20} 个)" if len(t['required_fields']) > 20 else ""),
            "核心字段(全部前20)": " | ".join([f["field"] for f in t["fields"][:20]]),
        })
    summary_df = pd.DataFrame(summary_rows)
    summary_df = summary_df.sort_values("Walmart Product Type")
    out_summary = OUTPUT_DIR / "pt_templates_summary.xlsx"
    summary_df.to_excel(out_summary, index=False)
    print(f"✓ 汇总表: {out_summary}")

    # 3. 逐 PT 明细 Excel (一个 Sheet 每个 PT 字段清单) —— 改为单一大表
    detail_rows = []
    for pt, t in templates.items():
        for f in t["fields"]:
            enum_str = ""
            if f["enum"]:
                enum_str = str(f["enum"])[:200]
                if f["enum_total"]:
                    enum_str += f" (共{f['enum_total']}个)"
            detail_rows.append({
                "Walmart Product Type": pt,
                "字段名": f["field"],
                "必填": "是" if f["required"] else "否",
                "类型": f["type"],
                "描述": f["desc"][:300] if f["desc"] else "",
                "枚举值": enum_str,
                "完整约束": json.dumps(f["detail"], ensure_ascii=False)[:500] if isinstance(f["detail"], dict) else str(f["detail"])[:500],
            })
    detail_df = pd.DataFrame(detail_rows)
    detail_df = detail_df.sort_values(["Walmart Product Type", "必填", "字段名"],
                                        ascending=[True, True, True])
    out_detail = OUTPUT_DIR / "pt_templates_all_fields.xlsx"
    # Excel 单 sheet 最多 1048576 行, 应该够
    detail_df.to_excel(out_detail, index=False)
    print(f"✓ 全字段明细: {out_detail} ({len(detail_df):,} 行)")

    # 统计
    print(f"\n统计:")
    print(f"  PT 数: {len(templates)}")
    print(f"  平均字段数: {sum(t['total_fields'] for t in templates.values()) / len(templates):.1f}")
    print(f"  平均必填数: {sum(t['required_count'] for t in templates.values()) / len(templates):.1f}")
    print(f"  字段最多的 5 个 PT:")
    top = sorted(templates.items(), key=lambda x: -x[1]["total_fields"])[:5]
    for pt, t in top:
        print(f"    {pt}: {t['total_fields']} 字段 ({t['required_count']} 必填)")
    print(f"  字段最少的 5 个 PT:")
    bottom = sorted(templates.items(), key=lambda x: x[1]["total_fields"])[:5]
    for pt, t in bottom:
        print(f"    {pt}: {t['total_fields']} 字段 ({t['required_count']} 必填)")


if __name__ == "__main__":
    main()
