# Skills 目录页后端设计文档

**日期：** 2026-04-03
**作者：** Codex
**状态：** 待实现

---

## 1. 概述

### 1.1 背景

系统计划新增一个 Skills 目录页，用于展示可用技能的索引信息。

本次方案明确约束为：

- Skill 的真实内容全部存放在 GitLab 仓库中
- 系统后端不存储 `SKILL.md` 正文
- 系统后端不存储技能包文件
- 后端仅维护可展示、可检索、可跳转的索引信息

### 1.2 目标

后端提供一套轻量 Skills API，支持：

1. Skills 列表查询
2. 关键词筛选
3. 标签筛选
4. Skill 详情查询
5. 返回 GitLab 跳转链接

### 1.3 非目标

本期不包含：

- Skill 内容托管
- 技能包上传与下载
- 自动解析 GitLab 仓库目录
- 多版本历史管理
- 审核流与发布流

---

## 2. 设计原则

本次后端设计遵循以下原则：

1. 只维护索引，不维护正文
2. 只支持当前页面所需字段，不提前做复杂平台化设计
3. 数据模型尽量简单，优先满足展示和跳转
4. 保留后续扩展空间，但不在本期过度建模

---

## 3. 数据模型设计

### 3.1 主表：`skills`

建议新增一张主表保存 Skills 目录信息。

字段建议如下：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | int | 主键 |
| `slug` | varchar(100) | 技能唯一标识 |
| `name` | varchar(255) | 技能名称 |
| `description` | text | 简要描述 |
| `version` | varchar(50) | 当前展示版本号 |
| `author_name` | varchar(255) | 创建人或维护人展示名 |
| `install_command` | varchar(512) | 安装命令 |
| `gitlab_repo_url` | varchar(1024) | GitLab 仓库地址 |
| `repo_path` | varchar(512) | 仓库内目录路径 |
| `gitlab_tree_url` | varchar(1024) | 仓库目录跳转地址 |
| `gitlab_skill_doc_url` | varchar(1024) | `SKILL.md` 跳转地址，可为空 |
| `tags_json` | text | 标签 JSON 数组 |
| `is_active` | bool | 是否启用 |
| `updated_at` | datetime | 最近更新时间 |
| `created_at` | datetime | 创建时间 |

### 3.2 为什么本期不拆版本表

当前页面只需要展示一个版本号，不涉及：

- 历史版本列表
- 多版本切换
- 版本回滚
- 版本对比

因此本期直接将 `version` 放在 `skills` 表中即可。

后续若出现明确多版本管理需求，再拆分 `skill_versions` 表。

### 3.3 为什么标签先用 `tags_json`

当前标签仅用于：

- 列表展示
- 前端筛选

如果优先追求实现速度，可先将标签存为 JSON 数组，例如：

```json
["GitHub", "开发效率", "代码协作"]
```

该方案的优点：

- 表结构简单
- 初始化快
- 便于直接返回前端

缺点是数据库内标签检索能力稍弱，但对本期来说可接受。

如后续标签体系需要：

- 标签管理
- 标签统计
- 标签重命名
- 严格去重

再拆出 `skill_tags` 与关系表即可。

---

## 4. 数据来源

系统不读取 Skill 正文，只维护索引数据。

因此 Skills 数据来源建议有两种可选方式：

### 4.1 手工录入

由管理员直接写入数据库字段：

- 名称
- 描述
- 版本
- 标签
- GitLab 仓库链接
- `SKILL.md` 链接

优点：

- 最快落地
- 后端逻辑最轻

### 4.2 脚本导入

后续可以增加一个离线脚本，从 GitLab 仓库约定目录中读取索引信息，再批量写入数据库。

本期建议先采用手工录入方案。

---

## 5. API 设计

### 5.1 列表接口

建议新增：

- `GET /api/v1/skills`

支持查询参数：

- `keyword`
- `tag`
- `page`
- `page_size`

返回示例：

```json
{
  "items": [
    {
      "id": 1,
      "slug": "github-pr-assistant",
      "name": "GitHub PR Assistant",
      "description": "帮助查看 PR、总结评论、处理 review 与发布流程。",
      "version": "v1.8.4",
      "author_name": "平台团队",
      "install_command": "npx skills install github-pr-assistant",
      "tags": ["GitHub", "开发效率", "代码协作"],
      "updated_at": "2026-04-03T10:00:00Z",
      "gitlab_repo_url": "https://gitlab.example.com/ai/skills",
      "gitlab_tree_url": "https://gitlab.example.com/ai/skills/-/tree/main/skills/github-pr-assistant",
      "gitlab_skill_doc_url": "https://gitlab.example.com/ai/skills/-/blob/main/skills/github-pr-assistant/SKILL.md"
    }
  ],
  "total": 1,
  "page": 1,
  "page_size": 20
}
```

### 5.2 详情接口

建议新增：

- `GET /api/v1/skills/{slug}`

返回示例：

```json
{
  "id": 1,
  "slug": "github-pr-assistant",
  "name": "GitHub PR Assistant",
  "description": "帮助查看 PR、总结评论、处理 review 与发布流程。",
  "version": "v1.8.4",
  "author_name": "平台团队",
  "install_command": "npx skills install github-pr-assistant",
  "tags": ["GitHub", "开发效率", "代码协作"],
  "updated_at": "2026-04-03T10:00:00Z",
  "gitlab_repo_url": "https://gitlab.example.com/ai/skills",
  "repo_path": "skills/github-pr-assistant",
  "gitlab_tree_url": "https://gitlab.example.com/ai/skills/-/tree/main/skills/github-pr-assistant",
  "gitlab_skill_doc_url": "https://gitlab.example.com/ai/skills/-/blob/main/skills/github-pr-assistant/SKILL.md"
}
```

### 5.3 错误语义

建议：

- `slug` 不存在时返回 `404`
- 查询参数非法时返回 `400`

---

## 6. 后端分层建议

按当前项目结构，建议新增：

```text
app/
├── api/
│   └── skills.py
├── domain/
│   └── skills/
│       ├── __init__.py
│       ├── service.py
│       └── queries.py
└── core/
    └── models.py
```

职责建议：

- `app/core/models.py`
  新增 `Skill` ORM 模型
- `app/domain/skills/queries.py`
  负责列表查询、详情查询、筛选
- `app/domain/skills/service.py`
  做 DTO 组装与标签解析
- `app/api/skills.py`
  暴露 REST API

---

## 7. ORM 设计建议

建议新增 ORM：

```python
class Skill(Base):
    __tablename__ = "skills"

    id = Column(Integer, primary_key=True)
    slug = Column(String(100), nullable=False, unique=True)
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=False, default="")
    version = Column(String(50), nullable=False, default="")
    author_name = Column(String(255), nullable=False, default="")
    install_command = Column(String(512), nullable=True)
    gitlab_repo_url = Column(String(1024), nullable=False)
    repo_path = Column(String(512), nullable=True)
    gitlab_tree_url = Column(String(1024), nullable=False)
    gitlab_skill_doc_url = Column(String(1024), nullable=True)
    tags_json = Column(Text, nullable=False, default="[]")
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
```

### 7.1 索引建议

建议增加：

- `slug` 唯一索引
- `is_active` 普通索引
- `updated_at` 普通索引

如果后续需要更强的关键词搜索，再补全文检索方案。

---

## 8. 查询逻辑建议

### 8.1 列表过滤规则

列表接口建议默认只返回：

- `is_active = true`

筛选规则：

- `keyword`：匹配 `name` 和 `description`
- `tag`：在 `tags_json` 中匹配指定标签

### 8.2 排序规则

本期建议按：

- `updated_at desc`

排序，足够支撑当前页面“最新更新时间”展示。

---

## 9. GitLab 链接策略

本方案的关键是后端直接维护跳转链接，而不是请求时动态拼装复杂逻辑。

建议每条 Skill 直接保存：

- 仓库首页链接
- 目录链接
- `SKILL.md` 链接

这样有几个好处：

1. 前端直接可用
2. 不依赖后端再理解 GitLab URL 规则
3. 仓库分支、目录层级变化时，可手动修正数据

---

## 10. 管理方式建议

虽然本期只讨论查询页，但后端数据总要有维护方式。

建议短期采用以下方式之一：

1. 直接写初始化 SQL 或 seed 脚本
2. 写一个简单的内部管理脚本

本期不建议为了录入功能额外做完整后台页面。

---

## 11. 实施步骤

建议按以下顺序实现：

1. 新增 `skills` 表 migration
2. 在 `core/models.py` 中新增 `Skill` 模型
3. 新增 `domain/skills` 查询逻辑
4. 新增 `api/skills.py`
5. 将路由接入主路由注册
6. 增加最小测试
7. 写 seed 数据导入脚本或初始化数据

---

## 12. 测试建议

至少补充以下测试：

1. Skills 列表接口返回成功
2. `keyword` 过滤生效
3. `tag` 过滤生效
4. `slug` 详情接口返回成功
5. 不存在的 `slug` 返回 `404`

---

## 13. 验收标准

后端完成后，应满足：

1. 可返回 Skills 列表
2. 可按关键词和标签过滤
3. 可返回单个 Skill 详情
4. 返回数据中包含 GitLab 仓库和 `SKILL.md` 跳转链接
5. 不依赖本地 Skill 内容存储

