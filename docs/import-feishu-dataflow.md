# scripts/import_feishu.py 导入逻辑数据流

本文梳理 `scripts/import_feishu.py` 的主要数据流：参数解析、飞书 API 拉取、部门入库、用户入库、事务提交。

## 总体数据流图

```mermaid
flowchart TD
    Start([开始]) --> ParseArgs[解析命令行参数]
    ParseArgs --> LoadConfig[加载配置并初始化日志]
    LoadConfig --> CheckFeishuConfig[检查 feishu 配置与 root_department_id]
    CheckFeishuConfig --> InitClient[初始化 FeishuClient 与 DB Session]

    InitClient --> DeptTraverse[递归遍历飞书部门树]
    DeptTraverse --> DeptCreate[按层级创建或复用本地部门]
    DeptCreate --> BuildDeptMap[建立 dept_mapping open_department_id -> department_id]

    BuildDeptMap --> UserImport[按部门拉取飞书用户并导入]
    UserImport --> CommitTx[提交数据库事务]
    CommitTx --> End([结束])

    CheckFeishuConfig -->|配置缺失| ExitWithLog[记录错误并返回]
    ExitWithLog --> End
```

## 部门导入子流程

```mermaid
flowchart TD
    D1[读取 root_department_id 详情并加入 departments 列表] --> D2[调用 children API 获取子部门]
    D2 --> D3[遍历子部门并提取 open_department_id]
    D3 --> D4[检查 visited 防止重复递归]
    D4 --> D5[获取子部门详情 name]
    D5 --> D6[写入 departments 列表: open_department_id name parent_open_id]
    D6 --> D2

    D6 --> D7[遍历结束后进入 create_departments]
    D7 --> D8[按 parent_open_id 先后顺序处理]
    D8 --> D9[计算 parent_id: 由 dept_mapping 映射父部门]
    D9 --> D10[按 name + parent_id 查询本地是否存在]

    D10 -->|存在| D11[复用已有部门并更新 dept_mapping]
    D10 -->|不存在| D12[创建 Department 并 flush]
    D12 --> D13[生成 path 根部门: id/ 子部门: parent.path + id/]
    D13 --> D14[更新 dept_mapping]

    D11 --> D15[继续下一个部门]
    D14 --> D15
```

## 用户导入子流程

```mermaid
flowchart TD
    U1[遍历 open_department_ids] --> U2[用 dept_mapping 找本地 department_id]
    U2 --> U3[调用 users API 拉取该部门用户 分页]
    U3 --> U4[遍历每个 feishu_user]

    U4 --> U5[提取 email worker_id name]
    U5 --> U6[按 email 查本地用户]
    U6 --> U7[按 worker_id 查本地用户]
    U7 --> U8[按 name 查本地用户]

    U6 -->|命中| U9[更新 name department_id 并安全更新 worker_id]
    U7 -->|命中| U10[工号已存在 直接复用该用户]
    U8 -->|命中| U11[更新 department_id 并安全更新 worker_id]

    U6 -->|未命中| U7
    U7 -->|未命中| U8
    U8 -->|未命中| U12[创建新用户]
    U12 --> U13[分配递减负数 gitlab_user_id]

    U9 --> U14[统计 updated]
    U10 --> U14
    U11 --> U14
    U13 --> U15[统计 new]

    U14 --> U16[继续下一个用户]
    U15 --> U16
```

## 关键匹配规则（当前实现）

- 部门匹配：`name + parent_id`
- 运行时部门映射：`dept_mapping[open_department_id] = department.id`
- 用户匹配优先级：`email -> worker_id -> name`
- `worker_id` 更新：通过安全检查避免唯一约束冲突
- 新用户 `gitlab_user_id`：使用负数递减策略避免唯一冲突
