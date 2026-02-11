# Testing Quality Spec

## ADDED Requirements

### Requirement: TQ-001 行过滤逻辑应可回归验证
系统 MUST 提供自动化单元测试验证行过滤逻辑在空行、纯空白、注释和扩展名差异场景下行为稳定。

#### Scenario: 过滤空白与注释行
- **WHEN** 输入包含空行、纯空白与注释行
- **THEN** 测试断言过滤结果只保留有效代码行

### Requirement: TQ-002 Diff 新增提取应忽略元信息
系统 MUST 提供自动化单元测试验证 unified diff 解析时只提取真实新增代码行，忽略 `+++`、`---`、`@@` 等元信息。

#### Scenario: 提取新增并忽略元信息
- **WHEN** diff 文本同时包含元信息与新增行
- **THEN** 测试断言仅提取真实新增代码行

### Requirement: TQ-003 有效新增抵消规则应可验证
系统 MUST 提供自动化单元测试验证有效新增抵消规则，包括空白等价替换、内容变化替换与重复行多重集抵消。

#### Scenario: 空白等价替换不计新增
- **WHEN** 同一文件 diff 出现 `-aaa` 与 `+   aaa`
- **THEN** 测试断言有效新增为 0

### Requirement: TQ-004 AI 行匹配边界应可验证
系统 MUST 提供自动化单元测试验证 AI 行匹配中的 tab/空格归一匹配和单条 AI 行唯一匹配约束。

#### Scenario: 匹配归一化与唯一约束
- **WHEN** commit 新增行与 AI 行存在 tab/空格差异且 commit 含重复行
- **THEN** 测试断言可匹配且同一 AI 行不会被重复计数
