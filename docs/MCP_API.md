# MCP服务管理API文档

## 概述

MCP服务管理API提供了一组RESTful端点，用于管理MCP (Model Context Protocol) 服务及其配置。

## 数据库模型

### MCPService 表
- id: 主键
- name: 服务名称（唯一）
- description: 服务描述
- service_type: 服务类型（stdio, sse, websocket）
- command: 启动命令（用于stdio类型）
- args: 命令参数（JSON数组）
- url: 服务URL（用于sse/websocket类型）
- enabled: 是否启用
- timeout: 超时时间（秒）
- created_at: 创建时间
- updated_at: 更新时间

### MCPConfig 表
- id: 主键
- service_id: 关联的服务ID
- key: 配置键（在服务内唯一）
- value: 配置值
- value_type: 值类型（string, int, bool, json）
- description: 配置描述
- created_at: 创建时间
- updated_at: 更新时间

## API端点

### 服务管理

#### 获取服务列表
GET /api/v1/mcp/services

查询参数：
- page: 页码（默认1）
- page_size: 每页数量（默认20，最大100）
- enabled_only: 仅返回启用的服务（默认false）
- service_type: 按服务类型过滤

#### 创建服务
POST /api/v1/mcp/services

请求体：
{
  "name": "my-service",
  "description": "My MCP service",
  "service_type": "stdio",
  "command": "node",
  "args": ["server.js"],
  "enabled": true,
  "timeout": 30
}

#### 获取服务详情
GET /api/v1/mcp/services/{service_id}

#### 更新服务
PATCH /api/v1/mcp/services/{service_id}

#### 删除服务
DELETE /api/v1/mcp/services/{service_id}

### 配置管理

#### 获取服务配置列表
GET /api/v1/mcp/services/{service_id}/config

#### 添加配置
POST /api/v1/mcp/services/{service_id}/config

#### 获取配置详情
GET /api/v1/mcp/services/{service_id}/config/{config_id}

#### 更新配置
PATCH /api/v1/mcp/services/{service_id}/config/{config_id}

#### 删除配置
DELETE /api/v1/mcp/services/{service_id}/config/{config_id}

## 代码结构

app/
├── api/
│   └── mcp.py                    # MCP API路由
├── domain/
│   └── mcp/
│       ├── __init__.py
│       ├── models.py             # Pydantic模型
│       ├── schemas.py            # 请求/响应模式
│       └── service.py            # 业务逻辑
└── core/
    └── models.py                 # 数据库模型（MCPService, MCPConfig）

## 迁移

数据库迁移文件：alembic/versions/0007_add_mcp_services.py
