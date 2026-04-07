# 部署说明

本目录包含用于部署和测试 logtrace-sdk 示例应用的 Docker 配置。

## 文件说明

- `Dockerfile` - 通用的 Dockerfile，支持所有示例应用（FastAPI、Flask、非 Web 服务）
- `docker-compose.yml` - Docker Compose 配置，包含：
  - Jaeger（分布式追踪 UI）
  - Elasticsearch（日志存储）
  - Kibana（日志可视化）
  - OpenTelemetry Collector（OTEL 数据收集器）
  - FastAPI 示例应用
  - Flask 示例应用
  - 非 FastAPI 后台服务示例
- `otel-collector-config.yaml` - OpenTelemetry Collector 配置

## 快速开始

### 启动所有服务

```bash
cd deploy
docker-compose up -d
```

这将启动：
- **Jaeger UI**: http://localhost:16686（分布式追踪）
- **Kibana**: http://localhost:5601（日志查询和可视化）
- **Elasticsearch**: http://localhost:9200（日志存储）
- **FastAPI 示例**: http://localhost:8000
- **Flask 示例**: http://localhost:5000
- **非 FastAPI 服务**: 后台运行（无 HTTP 端口）

### 只启动特定服务

```bash
# 只启动 FastAPI 示例
docker-compose up -d fastapi-demo

# 只启动 Flask 示例
docker-compose up -d flask-demo

# 只启动非 FastAPI 服务
docker-compose up -d non-fastapi-demo
```

### 查看日志

```bash
# 查看所有服务日志
docker-compose logs -f

# 查看特定服务日志
docker-compose logs -f fastapi-demo
docker-compose logs -f flask-demo
docker-compose logs -f non-fastapi-demo
```

### 停止服务

```bash
docker-compose down
```

## 测试示例应用

### FastAPI 示例

```bash
# 访问健康检查
curl http://localhost:8000/hello

# 访问用户接口
curl http://localhost:8000/user/123
```

### Flask 示例

```bash
# 访问健康检查
curl http://localhost:5000/health

# 访问 hello 接口
curl http://localhost:5000/hello

# 访问用户接口
curl http://localhost:5000/user/123
```

### 查看追踪数据

1. 打开 Jaeger UI: http://localhost:16686
2. 选择服务（`demo-fastapi`、`demo-flask` 或 `demo-backend-service`）
3. 点击 "Find Traces" 查看追踪数据

### 查看日志数据（Elasticsearch + Kibana）

**正式使用流程**：应用只需要配置 OTEL，日志会自动通过 OTEL Collector 收集并发送到 Elasticsearch。

#### 工作原理

1. **应用输出日志**：SDK 输出结构化 JSON 日志到 stdout
2. **Docker 收集日志**：Docker 默认使用 `json-file` logging driver，将日志保存到 `/var/lib/docker/containers/`
3. **OTEL Collector 收集**：使用 `filelog` receiver 读取 Docker 日志文件
4. **发送到 ES**：OTEL Collector 解析日志并发送到 Elasticsearch

#### 配置说明

**应用端配置**（用户只需要配置这些）：

```python
from logtrace.logger import configure_logging
from logtrace.telemetry import setup_telemetry

# 1. 配置日志（输出 JSON 到 stdout）
configure_logging(
    service_name="my-service",
    environment="production",
)

# 2. 配置 OpenTelemetry（发送追踪数据到 OTEL Collector）
setup_telemetry(
    service_name="my-service",
    otlp_endpoint="http://otel-collector:4317",  # OTEL Collector 地址
)
```

**基础设施配置**（运维人员配置）：

- OTEL Collector 已配置 `filelog` receiver 收集容器日志
- OTEL Collector 已配置 `elasticsearch` exporter 发送日志到 ES
- 无需修改应用代码

#### 本地测试流程

1. **启动所有服务**：
```bash
cd deploy
docker-compose up -d
```

2. **生成日志**：
```bash
# 访问应用接口，生成日志
curl http://localhost:8000/hello
curl http://localhost:8000/user/123
```

3. **在 Kibana 中查看日志**：
   - 访问 http://localhost:5601
   - 创建 Data View：`logtrace-logs*`
   - 在 Discover 中查看日志

#### 使用 Kibana 查看日志

1. **访问 Kibana**: http://localhost:5601
2. **首次使用需要创建索引模式**：
   - 进入 Management → Stack Management → Index Patterns
   - 点击 "Create index pattern"
   - 输入索引名称：`logtrace-logs*`
   - 选择时间字段：`timestamp` 或 `@timestamp`
   - 点击 "Create index pattern"
3. **查看日志**：
   - 进入 Discover 页面
   - 选择 `logtrace-logs*` 索引模式
   - 可以按 `service`、`request_id`、`trace_id` 等字段过滤和搜索
4. **通过 trace_id 关联日志和追踪**：
   - 在 Kibana 中找到日志的 `trace_id`
   - 在 Jaeger 中搜索该 `trace_id` 查看完整的追踪链路

### 直接查询 Elasticsearch

```bash
# 查看索引
curl http://localhost:9200/_cat/indices

# 查询日志（最近 10 条）
curl -X GET "http://localhost:9200/logtrace-logs/_search?pretty" -H 'Content-Type: application/json' -d'
{
  "size": 10,
  "sort": [{"timestamp": {"order": "desc"}}]
}'

# 按服务名称查询
curl -X GET "http://localhost:9200/logtrace-logs/_search?pretty" -H 'Content-Type: application/json' -d'
{
  "query": {
    "term": {"service": "demo-fastapi"}
  }
}'

# 按 trace_id 查询
curl -X GET "http://localhost:9200/logtrace-logs/_search?pretty" -H 'Content-Type: application/json' -d'
{
  "query": {
    "term": {"trace_id": "your-trace-id-here"}
  }
}'
```

## 自定义部署

### 使用通用 Dockerfile 构建单个服务

```bash
# 构建 FastAPI 示例
docker build -f deploy/Dockerfile \
  --build-arg EXAMPLE_TYPE=fastapi \
  --build-arg RUN_COMMAND='uvicorn examples.fastapi_app:app --host 0.0.0.0 --port 8000' \
  -t logtrace-fastapi-demo .

# 构建 Flask 示例
docker build -f deploy/Dockerfile \
  --build-arg EXAMPLE_TYPE=flask \
  --build-arg RUN_COMMAND='python examples/flask_app.py' \
  -t logtrace-flask-demo .

# 构建非 FastAPI 服务
docker build -f deploy/Dockerfile \
  --build-arg EXAMPLE_TYPE=none \
  --build-arg RUN_COMMAND='python examples/non_fastapi_service.py' \
  -t logtrace-backend-demo .
```

## 环境变量

所有示例应用支持以下环境变量：

- `OTLP_ENDPOINT` - OpenTelemetry 导出端点（默认: `http://otel-collector:4317`）
- `LOGTRACE_ENABLE_OTEL` - 启用 OpenTelemetry（默认: `true`）
- `LOGTRACE_ENABLE_SENTRY` - 启用 Sentry（默认: `false`）
- `LOGTRACE_SERVICE_NAME` - 服务名称
- `LOGTRACE_ENVIRONMENT` - 环境名称（默认: `production`）
- `LOGTRACE_LOG_LEVEL` - 日志级别（默认: `INFO`）

## 架构说明

```
┌─────────────┐
│  FastAPI    │──┐
│   Demo      │  │
└─────────────┘  │
                 │
┌─────────────┐  │    ┌──────────────┐    ┌──────────┐
│   Flask     │──┼───▶│ OTEL         │───▶│  Jaeger   │
│   Demo      │  │    │ Collector    │    │   UI      │
└─────────────┘  │    └──────────────┘    └──────────┘
                 │              │
┌─────────────┐  │              │
│ Non-FastAPI │──┘              │
│   Service   │                 │
└─────────────┘                 │
                                │
                                ▼
                        ┌──────────────┐
                        │ Elasticsearch│
                        └──────────────┘
                                │
                                ▼
                        ┌──────────────┐
                        │    Kibana     │
                        └──────────────┘
```

**数据流向：**
- **追踪数据（Traces）**: 应用 → OTEL Collector → Jaeger
- **日志数据（Logs）**: 应用 → OTEL Collector → Elasticsearch → Kibana

所有示例应用通过 OpenTelemetry Collector 将：
- 追踪数据发送到 Jaeger（用于分布式追踪）
- 日志数据发送到 Elasticsearch（用于日志存储和查询）

**日志格式：**
应用输出的结构化 JSON 日志包含以下字段：
- `service` - 服务名称
- `environment` - 环境名称
- `request_id` - 请求 ID
- `trace_id` - 追踪 ID（用于关联 Jaeger 追踪）
- `span_id` - Span ID
- `timestamp` - 时间戳
- `level` - 日志级别
- `event` - 事件名称
- 其他业务字段

