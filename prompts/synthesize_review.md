# 合成用例审核规范

合成用例默认 `status=pending-review`，**上线前必须人工审核后改为 `active`**。

## 审核检查项

| 检查项 | 说明 |
|---|---|
| 内容不重复 | 与已有 active 用例无实质性重复 |
| criteria 完整 | ✓ 通过条件和 ✗ 失败条件均有 |
| pass_criteria 清晰 | 通过判定摘要一句话可读 |
| query 真实 | 符合真实销售场景，不是刻意构造的极端问题 |
| judge_type 合理 | 选择了正确的判断方式 |
| ground_truth_ref 填写 | 数据准确性类用例必须填（L2 tier） |

## 激活步骤

1. 在飞书表格找到 `status=pending-review` 的行
2. 逐条完成以上检查
3. 确认无误后将 `status` 改为 `active`
4. 如需修改内容，直接在 `pending-review` 状态下改，不需要升版本
