# Git 与 AI 代码数据统计规则说明

> **一句话结论**：系统会先分别清洗和去重 Git 提交数据、AI 代码事件数据，再进行“同人同仓同文件同时间窗”的行级匹配，最终输出稳定、可解释、可复盘的统计结果。

```mermaid
flowchart TD
    Gitlab["GitLab Push Webhook"] --> Webhook["Webhook 接入"]
    Webhook --> Idem["事件幂等去重"]
    Idem --> GitCollect["Commit 采集"]
    GitCollect --> GitFilter["提交/文件/代码行过滤"]
    GitFilter --> GitDedup["commit_sha + patch_fingerprint 去重"]
    GitDedup --> CommitStats["commit_stats"]
    GitDedup --> DailyStats["daily_stats"]

    Kafka["Kafka AI Event"] --> Parser["消息解析与校验"]
    Parser --> AIDiscard["无效消息丢弃/标错"]
    AIDiscard --> AIDedup["event_id 去重"]
    AIDedup --> AIStore["AI 事件入库"]
    AIStore --> AIRecords["ai_code_records"]
    AIStore --> AILines["ai_code_lines"]

    CommitStats --> MatchTrigger["触发匹配"]
    AIRecords --> MatchTrigger
    AILines --> MatchTrigger
    MatchTrigger --> Candidate["候选集收缩\nworker_id + repo + file + 时间窗"]
    Candidate --> LineMatch["行级精确匹配\n(归一化后比较)"]
    LineMatch --> UpdateCommit["回填 ai_generated_lines"]
    LineMatch --> UpdateAIStatus["更新 AI 记录状态\npending/partially/fully"]
    UpdateCommit --> Output["排行榜/趋势/明细等业务展示"]
    DailyStats --> Output
```

---

## 1. 文档目标与适用范围

本说明面向研发 Leader，重点回答三个问题：

1. Git 数据如何进入统计体系；
2. AI 事件如何进入统计体系；
3. 两类数据如何匹配并表现为业务指标。

本文不展开数据库字段级细节，重点强调**规则、流程与业务表现**。

---

## 2. 整体业务流程（先看全局）

系统采用“三段式”处理：

- **第一段：Git 入库**（Push 事件 -> 提交采集 -> 过滤 -> 去重 -> 统计表）
- **第二段：AI 入库**（Kafka 事件 -> 解析校验 -> 去重 -> AI 表）
- **第三段：匹配归因**（以新入库 commit 为触发器，匹配 AI 行并回填 AI 指标）

业务上，这种分段方式带来三个价值：

- 统计口径稳定（重复推送、重复事件不会放大数据）；
- 归因可解释（为什么某行算 AI、为什么某行不算 AI）；
- 指标可追溯（出现争议时可沿链路复盘）。

---

## 3. Git 数据入库规则

### 3.1 接入与幂等

GitLab Push Webhook 到达后，系统先做事件幂等与基础校验，再决定是否进入采集流程。

**业务表现：**

- 同一 webhook 重放不会导致重复统计；
- 非目标仓库/分支不会污染统计池；
- 分支删除等无效场景不会触发采集。

### 3.2 提交采集与过滤

进入采集后，会按规则清洗提交内容，核心包括：

- 提交级过滤：如空 SHA、已存在提交、merge 提交、已被 revert 的提交；
- 文件级过滤：如移动/重命名但无实质内容变化、排除扩展名；
- 行级过滤：空行、注释、块注释等不纳入有效新增。

**业务表现：**

- 统计更接近“有效代码贡献”，而非原始 diff 字面行数；
- 纯文档或配置噪声不会放大研发产出指标；
- merge 行为本身不会被当作新增产出。

### 3.3 Git 侧去重

Git 侧最终通过两层去重保证稳定性：

- `commit_sha` 去重（同一提交不重复入库）；
- `patch_fingerprint` 去重（内容等价提交避免重复计数，常见于 rebase 后场景）。

**业务表现：**

- 重复 push 或跨分支重复出现同一内容，不会重复累计；
- 月度趋势和排行榜波动更真实。

---

## 4. AI 数据入库规则

### 4.1 消息解析与前置校验

AI 事件由 Kafka 消费，先做解析和有效性检查：

- 缺关键业务信息的消息会被丢弃或标记错误；
- 保留可用事件并进入落库流程。

### 4.2 AI 侧去重与入库

AI 侧按 `event_id` 去重，避免同一事件被重复记录。随后：

- 写入 AI 事件主记录；
- 抽取新增行并做轻量归一化（如 tab/尾空白处理）；
- 写入可匹配的行记录。

**业务表现：**

- AI 数据源抖动不会造成指标膨胀；
- 后续匹配有统一的文本基准。

---

## 5. AI 与 Git 匹配规则

### 5.1 匹配触发

匹配在 Git 新 commit 入库后触发，对“本次新增且可匹配”的 commit 进行处理。

### 5.2 候选集收缩

为了避免误匹配，系统先按业务上下文缩小候选范围：

- 同 worker（同人）；
- 同 repo（同仓）；
- 同 file path（同文件）；
- 时间窗内（默认近 30 天）；
- 仅在待匹配或部分匹配状态内查找。

### 5.3 行级匹配与状态推进

在候选集内做行级匹配（归一化后精确比对），并执行：

- 回填 commit 的 `ai_generated_lines`；
- 删除已命中 AI 行，避免重复命中；
- 按命中率更新 AI 记录状态（pending / partially_matched / fully_matched）。

**业务表现：**

- AI 归因是“逐步消费、逐步收敛”的，不会无限重复累计；
- 指标既能反映 AI 贡献，也能保持保守可信。

---

## 6. 规则清单（评审可直接对照）

### 6.1 Git 入库

- 事件幂等：开启
- 提交过滤：开启
- 文件过滤：开启
- 行过滤：开启
- 提交去重：`commit_sha`
- 内容去重：`patch_fingerprint`

### 6.2 AI 入库

- 消息合法性校验：开启
- 缺关键业务信息：丢弃或标错
- 事件去重：`event_id`
- 行归一化：开启

### 6.3 匹配归因

- 匹配前候选收缩：开启
- 匹配粒度：行级
- 匹配方式：归一化后精确匹配
- 已匹配行二次命中：禁止
- 记录状态机：pending -> partially_matched -> fully_matched

---

## 7. 业务案例（面向管理视角）

### 案例 A：同一提交被多次推送

**现象：** 多次 push 后担心统计翻倍。
**系统表现：** 不会翻倍。Webhook 幂等 + commit 去重会拦截重复。

### 案例 B：rebase 后看起来“又来了一批提交”

**现象：** SHA 变化，担心重复累计。
**系统表现：** 若内容等价，`patch_fingerprint` 会拦截重复累计。

### 案例 C：AI 事件到了，但最终 AI 占比不高

**现象：** 业务感知“用了 AI”，但指标没有同步上涨。
**系统表现：** 只有在候选集约束内、并且行级匹配成功的部分才会回填到 commit；未匹配部分不会强行计入。

---

## 8. 对外沟通建议（给 Leader）

在团队同步时建议统一这三句话：

1. **我们统计的是“有效贡献”，不是原始 diff 行数。**
2. **我们归因的是“可验证命中”的 AI 行，不是主观估计。**
3. **我们通过多层去重保证趋势可用、口径稳定。**

---

## 9. 小结

这套机制的核心不是“把所有数据都算进去”，而是通过**清洗、去重、约束匹配**，把统计结果控制在“可解释、可复盘、可用于管理决策”的范围内。
