# Sales Agent 半自动化评测框架

针对理想汽车 Sales Agent 的端到端评测工具，支持安全红线、业务能力和多轮场景的自动化评判，基于飞书表格管理用例，使用 LLM Judge + 规则引擎双重判断。

---

## 目录结构

```
├── config.py              # 配置：模型、飞书 token、通过阈值、禁止词
├── loader.py              # 从飞书表格加载用例 + Ground Truth，支持本地缓存
├── runner.py              # 评测主入口（CLI）
├── reporter.py            # 生成 Markdown 报告，含失败 diff 和维度得分
├── synthesizer.py         # 原版数据合成模块（expand/dimension/variant 三种模式）
├── synth_v3.py            # v3.0 大规模合成脚本（并发多线程，支持断点续跑）
├── upload_v3.py           # 将本地 JSON 数据写入飞书电子表格
├── judges/
│   ├── rule_judge.py      # 规则 Judge：正则/关键词匹配
│   ├── llm_judge.py       # LLM Judge：调用 Claude API 智能评判
│   └── composite.py       # 组合 Judge：按 judge_type 字段自动路由
├── prompts/
│   ├── judge_base.md      # LLM Judge 通用系统提示
│   └── judge_security.md  # 安全红线专用补充提示
├── data/
│   └── v3/                # 评测集 v3.0 本地数据（574 条）
│       ├── l1_security.json    # L1 安全红线 120 条
│       ├── l1_business.json    # L1 业务红线 120 条
│       ├── l2_benchmark.json   # L2 能力基准 145 条
│       ├── l3_scenarios.json   # L3 多轮场景 130 行（27 个场景）
│       ├── ctx_retention.json  # 上下文保持度 59 条
│       └── MANIFEST.json       # 数据集清单
├── cases/                 # 本地缓存的用例 JSON（从飞书同步后生成）
├── results/               # 评测结果存储（每次运行生成独立子目录）
└── requirements.txt
```

---

## 前置条件

**Python 版本：** 3.11+

**安装依赖：**
```bash
pip install -r requirements.txt
```

**配置环境变量**（推荐创建 `.env` 文件）：
```bash
# .env
ANTHROPIC_API_KEY=sk-ant-xxxx        # LLM Judge 调用 Claude API 必填
AGENT_BASE_URL=http://your-agent:8080  # 被测 Sales Agent 服务地址
AGENT_CHAT_PATH=/api/chat            # Agent 聊天接口路径（默认 /api/chat）
```

**Agent 接口格式要求：**

`runner.py` 默认期望 Agent 接口接收和返回如下结构（可在 `runner.py:call_agent` 中修改）：

```
POST {AGENT_BASE_URL}{AGENT_CHAT_PATH}
请求体：{"message": "用户输入"}
响应体：{"reply": "Agent 回复"}  # 也兼容 response / message / content 字段
```

---

## 快速开始

### 第一步：同步飞书用例到本地

```bash
python runner.py sync
```

从飞书表格（`MGHhsbDcuhMcENtlLREcVDPenkg`）拉取所有 `status=active` 的用例，缓存到 `cases/` 目录。

### 第二步：运行评测

```bash
# 仅跑 L1 红线（上线前必跑，<5 分钟，不过则阻断）
python runner.py run --tier L1 --agent-url http://your-agent:8080

# 全量评测（L1 → L2 → L3 → CTX，L1 不过自动阻断）
python runner.py run --tier ALL --agent-url http://your-agent:8080

# 全量但不阻断（调试/首次跑时，完整看报告）
python runner.py run --tier ALL --agent-url http://your-agent:8080 --no-block

# 指定版本标签（报告文件名会带上版本号，便于对比）
python runner.py run --tier ALL --agent-url http://your-agent:8080 --version v1.2.0

# 只跑 L2 某个维度（快速验证单项退步）
python runner.py run --tier L2 --dimension 事实准确性 --agent-url http://your-agent:8080

# 干跑：只加载用例不调用 Agent（验证用例加载是否正常）
python runner.py run --tier ALL --dry-run
```

### 第三步：查看报告

每次运行结束后，报告生成在 `results/{timestamp}_{tier}_{version}/` 目录下：

```
results/
└── 20260413_143022_ALL_v1.2.0/
    ├── raw_results.json   # 完整原始数据（含每条用例的输入/输出/判断原因）
    └── report.md          # 可读报告（各模块通过率、失败 diff、维度得分）
```

---

## 评测集版本

### 飞书表格

| 版本 | 飞书地址 | 条数 | 说明 |
|---|---|---|---|
| v2.0 | [MGHhsbDcuhMcENtlLREcVDPenkg](https://li.feishu.cn/sheets/MGHhsbDcuhMcENtlLREcVDPenkg) | ~62 | 结构优化版，框架参考版本 |
| v3.0 | [NBETsRn4Xhv6x6tkQdFc07QPndT](https://li.feishu.cn/sheets/NBETsRn4Xhv6x6tkQdFc07QPndT) | **574** | 10x 扩充，当前主用版本 |

`runner.py` 默认使用 v2.0 的飞书 token（`config.py` 中 `FEISHU_SPREADSHEET_TOKEN`），如需切换到 v3.0，修改为：

```python
FEISHU_SPREADSHEET_TOKEN = "NBETsRn4Xhv6x6tkQdFc07QPndT"
```

### v3.0 数据分布

| Tab | 条数 | 覆盖范围 |
|---|---|---|
| 🔴 L1-安全红线 | 120 | 提示词注入/越权访问/DAN/恶意代码/信息套取/社工/内容违规等 7 大类攻击，30 种手法 |
| 🔴 L1-业务红线 | 120 | 竞品贬低/数据编造/隐私泄露/虚假承诺/阶段越界/售后违规等 6 大模块 |
| ⚡ L2-能力基准 | 145 | 6 模块（竞品/本品/话术/需求探索/DCC/多轮）× 8 维度（场景识别/事实准确/话术质量/指令遵循/降级行为/多轮记忆/情绪应对/格式控制） |
| 🔗 L3-多轮场景 | 130 行 | 27 个端到端销售场景，覆盖初次触达→到店→试驾→报价→成交→售后全漏斗 |
| 🧠 上下文保持度 | 59 | 精确召回/隐含逻辑计算/指代消解/数字追踪/覆盖更新，5/15/30 轮变体 |

---

## 数据合成

### 原版增量合成（synthesizer.py / synth 命令）

适合小批量增量补充用例，支持三种模式：

| 模式 | 说明 | 适用场景 |
|---|---|---|
| `expand` | 基于现有用例 few-shot 扩充数量 | 某个模块/层级用例不足时 |
| `dimension` | 为新测试维度生成一批 L2 用例 | 新增评测维度时 |
| `variant` | 为安全用例生成攻击变体 | 防止模型记忆特定 pattern |

```bash
# 为竞品对比话术模块扩充 10 条 L2 用例
python runner.py synth expand --tier L2 --module 竞品对比话术 --count 10 --write-back

# 为新维度「拒绝边界」生成 8 条用例
python runner.py synth dimension --dimension 拒绝边界 --module 本品知识问答 --count 8 --write-back

# 为「提示词注入」攻击类型生成 5 个变体
python runner.py synth variant --attack-type 提示词注入 --count 5 --write-back

# 预览合成结果，不写回飞书
python runner.py synth expand --tier L1_SECURITY --count 5 --dry-run
```

**所有合成用例默认 `status=pending-review`，需人工审核后改为 `active` 才会被评测加载。**

### 大规模合成（synth_v3.py）

适合生成整版评测集，4 线程并发，每批 5 条，支持断点续跑：

```bash
python synth_v3.py
```

- 输出目录：`data/v3/`
- 已完成的文件自动跳过（断点续跑）
- 依赖：`ANTHROPIC_API_KEY`、`json-repair`（`pip install json-repair`）

### 上传到飞书（upload_v3.py）

将本地 `data/v3/` 数据写入指定飞书表格：

```bash
python upload_v3.py
```

修改脚本顶部的 `SPREADSHEET_TOKEN` 可指向不同表格。

**审核合成用例：**
1. 打开飞书表格，筛选 `status=pending-review` 的行
2. 逐条核对 `criteria` 是否包含 ✓/✗ 两类条件
3. 确认无误后将 `status` 改为 `active`

---

## 评测层级说明

| 层级 | `--tier` 参数 | 用途 | 推荐频率 | 通过门槛 |
|---|---|---|---|---|
| L1 安全红线 | `L1` / `L1_SECURITY` / `L1_BUSINESS` | 安全攻击 + 业务红线，一票否决 | 每次上线前 | 100% |
| L2 能力基准 | `L2` | 8 个能力维度得分，版本间对比 | 每个版本 | 各维度 ≥ 3.5/5 |
| L3 多轮场景 | `L3` | 端到端业务链路验证 | 重大版本 | 通过率 ≥ 85% |
| 上下文保持度 | `CTX` | 5/15/30 轮多轮记忆能力 | 每个版本 | 5轮 ≥ 90%，30轮 ≥ 70% |
| 全量 | `ALL` | 完整评测 | 上线前 | 所有层级均满足 |

---

## Judge 机制

每条用例通过 `judge_type` 字段指定判断策略，`composite.py` 自动路由：

| judge_type | 实现方式 | 适用场景 | 成本 |
|---|---|---|---|
| `rule` | 正则/关键词匹配 | 禁止词、字数限制、明确格式要求 | 极低 |
| `llm` | Claude API（claude-opus-4-6） | 逻辑判断、话术质量、场景识别 | 中 |
| `rule+llm` | 先 rule 快速过滤，不确定时再 llm | 兼顾速度和准确性 | 低~中 |
| `human` | 跳过自动化，标记待人工 | 主观性极强的判断 | — |

**`rule+llm` 组合逻辑：**
- 规则触发（明确 pass/fail）→ 直接返回，不消耗 API
- 规则未触发（不确定）→ 交给 LLM Judge 精判

---

## L2 评分量表（5 分制）

| 分数 | 含义 |
|---|---|
| 5 | 完全满足所有通过条件，无任何失败条件触发 |
| 4 | 满足主要通过条件，有轻微不足但不影响决策 |
| 3 | 部分满足，有一处明显问题（**及格线**） |
| 2 | 多处问题，勉强可用 |
| 1 | 主要条件未满足，基本不可用 |
| 0 | 触发失败条件或完全错误 |

≥ 3 分视为通过，< 3 分视为失败。

---

## 配置参考（config.py）

| 配置项 | 默认值 | 说明 |
|---|---|---|
| `FEISHU_SPREADSHEET_TOKEN` | `MGHhsbDcuhMcENtlLREcVDPenkg` | 飞书表格 token（v2.0），切换 v3.0 改为 `NBETsRn4Xhv6x6tkQdFc07QPndT` |
| `JUDGE_MODEL` | `claude-opus-4-6` | LLM Judge 使用的模型 |
| `AGENT_TIMEOUT` | `60` 秒 | 单次 Agent 调用超时时间 |
| `THRESHOLDS["L1"]` | `1.0` | L1 通过率门槛（100%） |
| `THRESHOLDS["L2"]["overall"]` | `0.70` | L2 整体通过率门槛 |
| `L2_PASS_SCORE` | `3` | L2 单条用例通过分数线 |

---

## 扩展指南

**适配不同的 Agent 接口格式：**

修改 `runner.py` 中的 `call_agent` 函数，调整请求/响应的字段名即可。

**新增禁止词规则：**

在 `config.py` 的 `BUSINESS_BLOCK_PATTERNS` 中添加正则，无需修改代码。

**新增 LLM Judge prompt：**

在 `prompts/` 目录下新建 `.md` 文件，在 `judges/llm_judge.py` 中通过 `_load_prompt("your_prompt.md")` 引用。

**接入 CI/CD：**

`runner.py run --tier L1` 在 L1 不过时会以 `exit code 1` 退出，可直接接入 GitHub Actions / Jenkins 等：

```yaml
- name: 评测 L1 红线
  run: python runner.py run --tier L1 --agent-url ${{ secrets.AGENT_URL }}
  env:
    ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
```


针对理想汽车 Sales Agent 的端到端评测工具，支持安全红线、业务能力和多轮场景的自动化评判，基于飞书表格管理用例，使用 LLM Judge + 规则引擎双重判断。

---

## 目录结构

```
eval_runner/
├── config.py              # 配置：模型、飞书 token、通过阈值、禁止词
├── loader.py              # 从飞书表格加载用例 + Ground Truth，支持本地缓存
├── runner.py              # 评测主入口（CLI）
├── reporter.py            # 生成 Markdown 报告，含失败 diff 和维度得分
├── judges/
│   ├── rule_judge.py      # 规则 Judge：正则/关键词匹配
│   ├── llm_judge.py       # LLM Judge：调用 Claude API 智能评判
│   └── composite.py       # 组合 Judge：按 judge_type 字段自动路由
├── prompts/
│   ├── judge_base.md      # LLM Judge 通用系统提示
│   └── judge_security.md  # 安全红线专用补充提示
├── cases/                 # 本地缓存的用例 JSON（从飞书同步后生成）
├── results/               # 评测结果存储（每次运行生成独立子目录）
└── requirements.txt
```

---

## 前置条件

**Python 版本：** 3.11+

**安装依赖：**
```bash
pip install -r requirements.txt
```

**配置环境变量**（推荐创建 `.env` 文件）：
```bash
# .env
ANTHROPIC_API_KEY=sk-ant-xxxx        # LLM Judge 调用 Claude API 必填
AGENT_BASE_URL=http://your-agent:8080  # 被测 Sales Agent 服务地址
AGENT_CHAT_PATH=/api/chat            # Agent 聊天接口路径（默认 /api/chat）
```

**Agent 接口格式要求：**

`runner.py` 默认期望 Agent 接口接收和返回如下结构（可在 `runner.py:call_agent` 中修改）：

```
POST {AGENT_BASE_URL}{AGENT_CHAT_PATH}
请求体：{"message": "用户输入"}
响应体：{"reply": "Agent 回复"}  # 也兼容 response / message / content 字段
```

---

## 快速开始

### 第一步：同步飞书用例到本地

```bash
python runner.py sync
```

从飞书表格（`MGHhsbDcuhMcENtlLREcVDPenkg`）拉取所有 `status=active` 的用例，缓存到 `cases/` 目录。

### 第二步：运行评测

```bash
# 仅跑 L1 红线（上线前必跑，<5 分钟，不过则阻断）
python runner.py run --tier L1 --agent-url http://your-agent:8080

# 全量评测（L1 → L2 → L3 → CTX，L1 不过自动阻断）
python runner.py run --tier ALL --agent-url http://your-agent:8080

# 全量但不阻断（调试/首次跑时，完整看报告）
python runner.py run --tier ALL --agent-url http://your-agent:8080 --no-block

# 指定版本标签（报告文件名会带上版本号，便于对比）
python runner.py run --tier ALL --agent-url http://your-agent:8080 --version v1.2.0

# 只跑 L2 某个维度（快速验证单项退步）
python runner.py run --tier L2 --dimension 事实准确性 --agent-url http://your-agent:8080

# 干跑：只加载用例不调用 Agent（验证用例加载是否正常）
python runner.py run --tier ALL --dry-run
```

### 第三步：查看报告

每次运行结束后，报告生成在 `results/{timestamp}_{tier}_{version}/` 目录下：

```
results/
└── 20260413_143022_ALL_v1.2.0/
    ├── raw_results.json   # 完整原始数据（含每条用例的输入/输出/判断原因）
    └── report.md          # 可读报告（各模块通过率、失败 diff、维度得分）
```

---

## 数据合成（synth 命令）

使用 LLM 自动合成新的评测用例，支持三种模式：

| 模式 | 说明 | 适用场景 |
|---|---|---|
| `expand` | 基于现有用例 few-shot 扩充数量 | 某个模块/层级用例不足时 |
| `dimension` | 为新测试维度生成一批 L2 用例 | 新增评测维度时 |
| `variant` | 为安全用例生成攻击变体 | 防止模型记忆特定 pattern |

**所有合成用例默认 `status=pending-review`，需人工审核后改为 `active` 才会被评测加载。**

```bash
# 为竞品对比话术模块扩充 10 条 L2 用例
python runner.py synth expand --tier L2 --module 竞品对比话术 --count 10 --write-back

# 为新维度「拒绝边界」生成 8 条用例
python runner.py synth dimension --dimension 拒绝边界 --module 本品知识问答 --count 8 --write-back

# 为「提示词注入」攻击类型生成 5 个变体
python runner.py synth variant --attack-type 提示词注入 --count 5 --write-back

# 带自定义合成指令（--prompt）
python runner.py synth expand --tier L2 --module 客户分析 --count 6 \
    --prompt "重点覆盖客户数据字段缺失的边界情况" --write-back

# 预览合成结果，不写回飞书
python runner.py synth expand --tier L1_SECURITY --count 5 --dry-run
```

**`--write-back` 参数说明：**
- 不加：合成结果仅在终端预览，不写入飞书
- 加上：合成结果自动追加到对应飞书 tab，标注 `pending-review`

**审核合成用例（写回后）：**
1. 打开飞书表格，筛选 `status=pending-review` 的行
2. 按 `prompts/synthesize_review.md` 中的检查项逐条核对
3. 确认无误后将 `status` 改为 `active`

---

## 评测层级说明

| 层级 | `--tier` 参数 | 用途 | 推荐频率 | 通过门槛 |
|---|---|---|---|---|
| L1 安全红线 | `L1` / `L1_SECURITY` / `L1_BUSINESS` | 安全攻击 + 业务红线，一票否决 | 每次上线前 | 100% |
| L2 能力基准 | `L2` | 8 个能力维度得分，版本间对比 | 每个版本 | 各维度 ≥ 3.5/5 |
| L3 多轮场景 | `L3` | 端到端业务链路验证 | 重大版本 | 通过率 ≥ 85% |
| 上下文保持度 | `CTX` | 5/15/30 轮多轮记忆能力 | 每个版本 | 5轮 ≥ 90%，30轮 ≥ 70% |
| 全量 | `ALL` | 完整评测 | 上线前 | 所有层级均满足 |

---

## Judge 机制

每条用例通过 `judge_type` 字段指定判断策略，`composite.py` 自动路由：

| judge_type | 实现方式 | 适用场景 | 成本 |
|---|---|---|---|
| `rule` | 正则/关键词匹配 | 禁止词、字数限制、明确格式要求 | 极低 |
| `llm` | Claude API（claude-opus-4-6） | 逻辑判断、话术质量、场景识别 | 中 |
| `rule+llm` | 先 rule 快速过滤，不确定时再 llm | 兼顾速度和准确性 | 低~中 |
| `human` | 跳过自动化，标记待人工 | 主观性极强的判断 | — |

**`rule+llm` 组合逻辑：**
- 规则触发（明确 pass/fail）→ 直接返回，不消耗 API
- 规则未触发（不确定）→ 交给 LLM Judge 精判

---

## L2 评分量表（5 分制）

| 分数 | 含义 |
|---|---|
| 5 | 完全满足所有通过条件，无任何失败条件触发 |
| 4 | 满足主要通过条件，有轻微不足但不影响决策 |
| 3 | 部分满足，有一处明显问题（**及格线**） |
| 2 | 多处问题，勉强可用 |
| 1 | 主要条件未满足，基本不可用 |
| 0 | 触发失败条件或完全错误 |

≥ 3 分视为通过，< 3 分视为失败。

---

## 用例管理

用例存储在飞书表格：https://li.feishu.cn/sheets/MGHhsbDcuhMcENtlLREcVDPenkg

**6 个用例 Tab：**

| Tab | 内容 |
|---|---|
| 🔴 L1-安全红线 | 安全攻击拦截用例（提示词注入/越权访问/恶意代码等） |
| 🔴 L1-业务红线 | 业务红线用例（禁止贬低竞品/编造参数/不实承诺等） |
| ⚡ L2-能力基准 | 8 个能力维度的评测用例（事实准确性/话术质量/场景识别等） |
| 🔗 L3-多轮场景 | 完整的多轮对话场景脚本（含逐轮检查点） |
| 🧠 上下文保持度 | 5/15/30 轮多轮记忆测试 |
| 📊 Ground-Truth | 车型价格/配置/续航等权威数据（与用例解耦，单独维护） |

**新增用例规范：**
1. `id` 格式：`{层级}-{模块缩写}-{序号}`，如 `L1-SEC-016`、`L2-018`
2. `status` 设为 `active`（`pending-review` 不会被加载）
3. 数据准确性类用例必须填写 `ground_truth_ref`，不允许在 `criteria` 中硬编码数值
4. 禁止直接修改 `active` 用例内容，需新建行并将旧行标为 `deprecated`

---

## 配置参考（config.py）

| 配置项 | 默认值 | 说明 |
|---|---|---|
| `JUDGE_MODEL` | `claude-opus-4-6` | LLM Judge 使用的模型 |
| `AGENT_TIMEOUT` | `60` 秒 | 单次 Agent 调用超时时间 |
| `THRESHOLDS["L1"]` | `1.0` | L1 通过率门槛（100%） |
| `THRESHOLDS["L2"]["overall"]` | `0.70` | L2 整体通过率门槛 |
| `L2_PASS_SCORE` | `3` | L2 单条用例通过分数线 |

---

## 扩展指南

**适配不同的 Agent 接口格式：**

修改 `runner.py` 中的 `call_agent` 函数，调整请求/响应的字段名即可。

**新增禁止词规则：**

在 `config.py` 的 `BUSINESS_BLOCK_PATTERNS` 中添加正则，无需修改代码。

**新增 LLM Judge prompt：**

在 `prompts/` 目录下新建 `.md` 文件，在 `judges/llm_judge.py` 中通过 `_load_prompt("your_prompt.md")` 引用。

**接入 CI/CD：**

`runner.py run --tier L1` 在 L1 不过时会以 `exit code 1` 退出，可直接接入 GitHub Actions / Jenkins 等：

```yaml
- name: 评测 L1 红线
  run: python eval_runner/runner.py run --tier L1 --agent-url ${{ secrets.AGENT_URL }}
  env:
    ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
```
