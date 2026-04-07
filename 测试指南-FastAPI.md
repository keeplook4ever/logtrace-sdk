# FastAPI 功能测试指南

按照文档逐步测试 FastAPI 相关的功能。

## 快速开始

**一键测试**（推荐）：
```bash
./test_fastapi.sh
```

脚本会自动执行所有测试场景并显示结果。

**手动测试**：按照下面的步骤逐步测试。

## 前置条件

确保服务已启动：

**启动所有服务**：
```bash
cd deploy
docker-compose up -d
```

**只启动特定服务**（推荐，更快）：
```bash
cd deploy
# 只启动 FastAPI 应用及其依赖（otel-collector, jaeger, elasticsearch）
docker-compose up -d fastapi-demo

# 或者只启动基础设施服务
docker-compose up -d jaeger elasticsearch kibana otel-collector

# 然后启动 FastAPI 应用
docker-compose up -d fastapi-demo
```

**常用命令**：
```bash
# 只启动 FastAPI 应用（会自动启动依赖服务）
docker-compose up -d fastapi-demo

# 只启动基础设施服务（不启动应用）
docker-compose up -d jaeger elasticsearch kibana otel-collector

# 停止单个服务
docker-compose stop fastapi-demo

# 重启单个服务
docker-compose restart fastapi-demo

# 查看单个服务的日志
docker-compose logs -f fastapi-demo

# 查看单个服务的状态
docker-compose ps fastapi-demo
```

**说明**：
- `docker-compose up -d <service_name>` 会启动指定服务及其依赖
- FastAPI 应用依赖 `otel-collector`，所以启动 `fastapi-demo` 时会自动启动 `otel-collector` 及其依赖（`jaeger`、`elasticsearch`）
- 如果只需要测试 FastAPI，可以只启动：`docker-compose up -d fastapi-demo`（会自动启动所需的基础设施）

检查服务状态：

```bash
docker-compose ps
```

应该看到：
- ✅ `fastapi-demo` - FastAPI 应用（端口 8000）
- ✅ `jaeger` - Jaeger UI（端口 16686）
- ✅ `elasticsearch` - ES（端口 9200）
- ✅ `kibana` - Kibana（端口 5601）

## 测试场景 1：只用 logger（简单接口）

### 测试步骤

1. **访问简单接口**：
```bash
curl http://localhost:8000/hello
```

2. **查看响应头**（验证 X-Request-ID）：
```bash
curl -v http://localhost:8000/hello 2>&1 | grep -i "x-request-id"
```

3. **查看应用日志**：
```bash
docker-compose logs --tail=5 fastapi-demo
```

4. **验证日志字段**：
   - ✅ 应该包含 `request_id`
   - ✅ 应该包含 `trace_id`（来自 FastAPI instrumentation 的请求级 span）
   - ✅ 应该包含 `span_id`
   - ✅ 应该包含 `service: "demo-fastapi"`
   - ✅ 应该包含 `environment: "dev"`

5. **在 Jaeger 中查看**：
   - 访问 http://localhost:16686
   - 选择服务：`demo-fastapi`
   - 点击 "Find Traces"
   - 应该看到：
     - 一个请求级 span：`GET /hello`
     - 一个子 span：`slow-work`（由 `trace_block` 创建）

### 预期结果

**日志输出示例**：
```json
{
  "event": "hello_api_called",
  "event_type": "hello",
  "request_id": "req_xxx",
  "trace_id": "4db4460e4936d2ffd9ce64f7158ec40b",
  "span_id": "a5d9d0d20eb91bf0",
  "service": "demo-fastapi",
  "environment": "dev",
  "level": "info",
  "timestamp": "2026-01-31T07:00:00Z"
}
```

**响应头**：
```
X-Request-ID: req_xxx
```

**Jaeger 视图**：
```
GET /hello (请求级 span)
  └── slow-work (子 span，由 trace_block 创建)
```

## 测试场景 2：logger + trace_method（复杂业务逻辑）

### 测试步骤

1. **访问用户接口**：
```bash
curl http://localhost:8000/user/123
```

2. **查看响应头**：
```bash
curl -v http://localhost:8000/user/123 2>&1 | grep -i "x-request-id"
```

3. **查看应用日志**：
```bash
docker-compose logs --tail=10 fastapi-demo | grep -E "api_get_user|get_user"
```

4. **验证日志字段**：
   - ✅ 应该包含 `request_id`
   - ✅ 应该包含 `trace_id`
   - ✅ 应该包含 `span_id`（注意：不同位置的日志，span_id 可能不同）

5. **在 Jaeger 中查看**：
   - 访问 http://localhost:16686
   - 选择服务：`demo-fastapi`
   - 搜索 trace（可以按 trace_id 搜索）
   - 应该看到：
     - 一个请求级 span：`GET /user/{user_id}`
     - 一个方法级 span：`get_user`（由 `@trace_method` 创建）
     - 一个子 span：`db_query`（由 `trace_block` 创建）

6. **验证 span 的 tags**：
   - 点击 `get_user` span，查看 Tags
   - 应该看到：`layer: service`（来自 `@trace_method` 的 attributes）
   - 点击 `db_query` span，查看 Tags
   - 应该看到：`table: users`、`operation: select`（来自 `trace_block` 的 attributes）

### 预期结果

**日志输出示例**：
```json
// 在路由处理函数中的日志
{
  "event": "api_get_user",
  "user_id": 123,
  "request_id": "req_xxx",
  "trace_id": "4db4460e4936d2ffd9ce64f7158ec40b",
  "span_id": "a5d9d0d20eb91bf0",  // 请求级 span 的 id
  ...
}

// 在 get_user 方法中的日志
{
  "event": "get_user_start",
  "user_id": 123,
  "request_id": "req_xxx",
  "trace_id": "4db4460e4936d2ffd9ce64f7158ec40b",
  "span_id": "dff0237db29e227e",  // get_user 方法 span 的 id
  ...
}
```

**Jaeger 视图**：
```
GET /user/{user_id} (请求级 span)
  └── get_user (方法级 span，由 @trace_method 创建)
      └── db_query (子 span，由 trace_block 创建)
```

**Span Tags**：
- `get_user` span：`layer: service`
- `db_query` span：`table: users`, `operation: select`

## 测试场景 3：验证不同场景的日志 span_id

### 测试步骤

1. **访问 /hello 接口**（包含 trace_block）：
```bash
curl http://localhost:8000/hello
```

2. **查看日志中的 span_id 变化**：
```bash
docker-compose logs fastapi-demo | grep "hello_api_called\|slow-work" | tail -2
```

3. **分析**：
   - `hello_api_called` 日志的 `span_id` 应该是请求级 span 的 id
   - 在 `trace_block` 内部的日志，`span_id` 应该是 `slow-work` span 的 id

## 测试场景 4：验证 request_id 传播

### 测试步骤

1. **带自定义 request_id 的请求**：
```bash
curl -H "X-Request-ID: custom-req-123" http://localhost:8000/hello
```

2. **查看响应头**（应该使用传入的 request_id）：
```bash
curl -v -H "X-Request-ID: custom-req-123" http://localhost:8000/hello 2>&1 | grep -i "x-request-id"
```

3. **查看日志**（应该包含自定义的 request_id）：
```bash
docker-compose logs fastapi-demo | grep "custom-req-123"
```

### 预期结果

- ✅ 响应头中的 `X-Request-ID` 应该是 `custom-req-123`
- ✅ 日志中的 `request_id` 应该是 `custom-req-123`

## 测试场景 5：在 Kibana 中查看日志

### 测试步骤

1. **生成一些日志**：
```bash
curl http://localhost:8000/hello
curl http://localhost:8000/user/123
curl http://localhost:8000/user/456
```

2. **访问 Kibana**：
   - 打开 http://localhost:5601

3. **创建 Data View**（如果还没有）：
   - 点击左侧菜单 **Management** → **Data Views**
   - 点击 **Create data view**
   - 输入名称：`logtrace-logs*`
   - 输入 Index pattern：`logtrace-logs*`
   - 选择 Time field：`@timestamp`
   - 点击 **Create data view**

4. **查看日志**：
   - 点击左侧菜单 **Discover**
   - 选择 `logtrace-logs*` data view
   - 应该能看到所有日志

5. **过滤日志**：
   - 按 `service: "demo-fastapi"` 过滤
   - 按 `request_id` 过滤
   - 按 `trace_id` 过滤

6. **关联追踪和日志**：
   - 在 Kibana 中找到日志的 `trace_id`
   - 在 Jaeger 中搜索该 `trace_id`
   - 应该能看到完整的追踪链路

## 测试场景 6：验证异常处理

### 测试步骤

1. **创建一个会抛出异常的接口**（临时测试）：
```python
@app.get("/error")
async def error_test():
    logger.info("error_test_start")
    try:
        raise ValueError("Test error")
    except Exception as e:
        logger.error("error_test_failed", error=str(e), exc_info=True)
        raise
```

2. **访问错误接口**：
```bash
curl http://localhost:8000/error
```

3. **查看日志**（应该包含异常信息）：
```bash
docker-compose logs fastapi-demo | grep "error_test"
```

4. **在 Jaeger 中查看**（span 应该标记为 error）：
   - 访问 http://localhost:16686
   - 找到 `GET /error` 的 trace
   - span 应该显示为 error 状态
   - 应该能看到异常信息

## 快速测试脚本

创建一个测试脚本，一键执行所有测试：

```bash
#!/bin/bash
# test_fastapi.sh

echo "=== 测试场景 1: 简单接口（只用 logger + trace_block）==="
curl -s http://localhost:8000/hello | jq .
echo ""

echo "=== 测试场景 2: 复杂接口（logger + trace_method + trace_block）==="
curl -s http://localhost:8000/user/123 | jq .
echo ""

echo "=== 测试场景 3: 自定义 request_id ==="
curl -s -H "X-Request-ID: custom-req-123" http://localhost:8000/hello | jq .
echo ""

echo "=== 查看最新日志 ==="
docker-compose logs --tail=10 fastapi-demo | grep -E "hello_api_called|api_get_user|get_user"
echo ""

echo "=== 测试完成 ==="
echo "访问 Jaeger: http://localhost:16686"
echo "访问 Kibana: http://localhost:5601"
```

## 验证清单

完成测试后，检查以下内容：

### 日志验证
- [ ] 所有日志都包含 `request_id`
- [ ] 所有日志都包含 `trace_id` 和 `span_id`（在有 span 的情况下）
- [ ] 日志格式为 JSON
- [ ] 日志包含 `service` 和 `environment` 字段

### 响应头验证
- [ ] 响应头包含 `X-Request-ID`
- [ ] 自定义的 `X-Request-ID` 请求头会被使用

### Jaeger 验证
- [ ] 可以看到请求级 span（由 `instrument_fastapi` 创建）
- [ ] 可以看到方法级 span（由 `@trace_method` 创建）
- [ ] 可以看到操作级 span（由 `trace_block` 创建）
- [ ] span 的 tags 正确显示
- [ ] span 的父子关系正确

### Kibana 验证
- [ ] 可以创建 Data View
- [ ] 可以查看日志
- [ ] 可以按 `request_id`、`trace_id` 等字段过滤
- [ ] 可以通过 `trace_id` 关联 Jaeger 追踪

## 常见问题

### 1. 日志中没有 trace_id 和 span_id

**原因**：可能没有活动的 span

**解决**：
- 确保调用了 `instrument_fastapi(app)`
- 确保调用了 `setup_telemetry()`

### 2. Jaeger 中看不到 span

**原因**：可能 OTEL Collector 没有正确配置

**解决**：
- 检查 `docker-compose logs otel-collector`
- 确保 `OTLP_ENDPOINT` 环境变量正确

### 3. Kibana 中看不到日志

**原因**：可能日志没有发送到 Elasticsearch

**解决**：
- 检查 Elasticsearch 中是否有索引：`curl http://localhost:9200/_cat/indices`
- 检查 OTEL Collector 配置

