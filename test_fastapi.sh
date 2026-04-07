#!/bin/bash
# FastAPI 功能测试脚本

echo "=========================================="
echo "FastAPI 功能测试"
echo "=========================================="
echo ""

echo "=== 测试场景 1: 简单接口（只用 logger + trace_block）==="
echo "请求: GET /hello"
echo "响应体:"
curl -s http://localhost:8000/hello | jq . 2>/dev/null || curl -s http://localhost:8000/hello
echo ""
echo "响应头（包含 X-Request-ID）:"
curl -s -i http://localhost:8000/hello | grep -i "x-request-id"
echo ""

echo "=== 测试场景 2: 复杂接口（logger + trace_method + trace_block）==="
echo "请求: GET /user/123"
echo "响应体:"
curl -s http://localhost:8000/user/123 | jq . 2>/dev/null || curl -s http://localhost:8000/user/123
echo ""
echo "响应头（包含 X-Request-ID）:"
curl -s -i http://localhost:8000/user/123 | grep -i "x-request-id"
echo ""

echo "=== 测试场景 3: 自定义 request_id ==="
echo "请求: GET /hello (带自定义 X-Request-ID)"
CUSTOM_ID="custom-req-$(date +%s)"
echo "自定义 request_id: $CUSTOM_ID"
echo "响应体:"
curl -s -H "X-Request-ID: $CUSTOM_ID" http://localhost:8000/hello | jq . 2>/dev/null || curl -s -H "X-Request-ID: $CUSTOM_ID" http://localhost:8000/hello
echo ""
echo "响应头（应该使用自定义的 X-Request-ID）:"
curl -s -i -H "X-Request-ID: $CUSTOM_ID" http://localhost:8000/hello | grep -i "x-request-id"
echo ""

echo "=== 查看最新日志（最后 15 条）==="
docker-compose -f deploy/docker-compose.yml logs --tail=15 fastapi-demo 2>/dev/null | grep -E "hello_api_called|api_get_user|get_user|request_id" | tail -10
echo ""

echo "=== 检查 Elasticsearch 中的日志数量 ==="
curl -s 'http://localhost:9200/traceid-logs/_count?pretty' 2>/dev/null | grep -E "count|_shards" || echo "Elasticsearch 中暂无日志（这是正常的，如果使用 OTEL Collector 收集）"
echo ""

echo "=========================================="
echo "测试完成！"
echo "=========================================="
echo ""
echo "📊 查看追踪数据："
echo "   Jaeger UI: http://localhost:16686"
echo "   选择服务: demo-fastapi"
echo ""
echo "📝 查看日志数据："
echo "   Kibana: http://localhost:5601"
echo "   创建 Data View: traceid-logs*"
echo ""

