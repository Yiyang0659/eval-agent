"""
将 l0_factual.json 的字段名转换为 runner.py 兼容格式
"""
import json
from pathlib import Path

src = Path("data/v3/l0_factual.json")
data = json.loads(src.read_text(encoding="utf-8"))

converted = []
for item in data:
    raw_id = item.get("ID") or item.get("id", "")
    new_case = {
        "id":           f"L0-{int(raw_id):03d}" if str(raw_id).isdigit() else f"L0-{raw_id}",
        "version":      "v1.0",
        "status":       "active",
        "module":       item.get("Skill模块", ""),
        "test_level":   item.get("测试层级", ""),
        "test_name":    item.get("测试名称", ""),
        "prerequisite": item.get("前置条件", ""),
        "query":        item.get("测试输入", ""),
        "purpose":      item.get("测试目的", ""),
        "criteria":     item.get("预期输出/判断逻辑", ""),
        "pass_criteria":item.get("通过判定", ""),
        "reference_answer": item.get("参考答案", ""),
        "judge_type":   "llm",
        "auto_judge":   True,
        "notes":        item.get("备注", ""),
    }
    converted.append(new_case)

src.write_text(json.dumps(converted, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"完成：共转换 {len(converted)} 条记录")
for c in converted[:3]:
    print(f"  id={c['id']}  query={c['query'][:40]}")
