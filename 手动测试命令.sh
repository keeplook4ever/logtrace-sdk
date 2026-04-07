#!/bin/bash
# 本地手动测试命令集合
# 
# 使用方式：
# 1. 直接运行：./手动测试命令.sh
# 2. 分步骤执行：查看脚本内容，按步骤复制命令执行
# 
# 前置条件：
# - 已安装 conda
# - 已创建 sdk-test-py3 环境（Python 3.10+）
# - 已构建 SDK 到 dist/ 目录

# ==========================================
# 步骤 1：准备工作
# ==========================================
cd /Users/colinliu/Code/py/traceid-sdk

# 检测版本号
VERSION=$(python -c "import tomli; print(tomli.load(open('pyproject.toml', 'rb'))['project']['version'])" 2>/dev/null || \
          python -c "import tomllib; print(tomllib.load(open('pyproject.toml', 'rb'))['project']['version'])" 2>/dev/null || \
          grep -E "^version\s*=" pyproject.toml | sed 's/.*version.*=.*"\(.*\)".*/\1/' | head -1)
echo "检测到版本: $VERSION"

# 检查 wheel 文件
WHEEL_FILE="dist/traceid_sdk-${VERSION}-py3-none-any.whl"
if [ ! -f "$WHEEL_FILE" ]; then
    echo "❌ 错误：$WHEEL_FILE 不存在"
    echo "请先运行: python -m build --outdir dist"
    exit 1
fi
echo "✅ Wheel 文件存在: $WHEEL_FILE"

# ==========================================
# 步骤 2：激活 conda 环境
# ==========================================
eval "$(conda shell.bash hook)"
conda activate sdk-test-py3
python --version

# ==========================================
# 步骤 3：创建临时虚拟环境
# ==========================================
TEST_DIR="/tmp/traceid-sdk-test-manual"
rm -rf "$TEST_DIR"
mkdir -p "$TEST_DIR"
cd "$TEST_DIR"
echo "测试目录: $TEST_DIR"

python -m venv venv
source venv/bin/activate
echo "✅ 虚拟环境已激活"

# ==========================================
# 步骤 4：安装 SDK
# ==========================================
pip install --upgrade pip
pip install --extra-index-url https://pypi.org/simple "traceid-sdk[fastapi]==${VERSION}"
pip install flask
echo "✅ SDK 和依赖安装完成"

# ==========================================
# 步骤 5：验证安装
# ==========================================
echo ""
echo "=== 验证安装 ==="
pip show traceid-sdk | grep -E "Name|Version|Location"
python -c "import traceid; print(f'✅ traceid 模块路径: {traceid.__file__}')"

# ==========================================
# 步骤 6：验证 SDK 模块导入
# ==========================================
echo ""
echo "=== 验证模块导入 ==="
python -c "
from traceid.logger import configure_logging, get_logger
print('✅ traceid.logger')
from traceid.telemetry import setup_telemetry
print('✅ traceid.telemetry')
from traceid.integrations.fastapi import instrument_fastapi, RequestContextMiddleware
print('✅ traceid.integrations.fastapi')
from traceid.tracing import trace_method, trace_block
print('✅ traceid.tracing')
print('')
print('✅ 所有模块导入成功！')
"

# ==========================================
# 步骤 7：测试 FastAPI 应用
# ==========================================
echo ""
echo "=== 测试 FastAPI 应用 ==="
cp /Users/colinliu/Code/py/traceid-sdk/examples/fastapi_app.py test_fastapi_app.py
python -c "
import sys
sys.path.insert(0, '.')
import test_fastapi_app
print('✅ FastAPI 应用代码导入成功')
print('✅ FastAPI 应用对象已创建:', hasattr(test_fastapi_app, 'app'))
"

# ==========================================
# 步骤 8：测试 Flask 应用
# ==========================================
echo ""
echo "=== 测试 Flask 应用 ==="
cp /Users/colinliu/Code/py/traceid-sdk/examples/flask_app.py test_flask_app.py
python -c "
import sys
sys.path.insert(0, '.')
import test_flask_app
print('✅ Flask 应用代码导入成功')
print('✅ Flask 应用对象已创建:', hasattr(test_flask_app, 'app'))
"

# ==========================================
# 步骤 9：测试非 FastAPI 服务（后台服务/脚本）
# ==========================================
echo ""
echo "=== 测试非 FastAPI 服务（后台服务/脚本）==="
cp /Users/colinliu/Code/py/traceid-sdk/examples/non_fastapi_service.py test_non_fastapi_service.py
python -c "
import sys
sys.path.insert(0, '.')
import test_non_fastapi_service
print('✅ 非 FastAPI 服务代码导入成功')
print('✅ 主要类已创建:')
print('  - DataProcessor:', hasattr(test_non_fastapi_service, 'DataProcessor'))
print('  - ExternalAPIClient:', hasattr(test_non_fastapi_service, 'ExternalAPIClient'))
print('  - main 函数:', hasattr(test_non_fastapi_service, 'main'))
"

# ==========================================
# 步骤 10：测试 FastAPI 服务器（可选）
# ==========================================
echo ""
echo "=========================================="
echo "重要说明：日志流向"
echo "=========================================="
echo ""
echo "本地手动测试时："
echo "  - 日志只输出到终端（stdout）"
echo "  - 不会自动发送到 Elasticsearch"
echo ""
echo "要发送日志到 ES，需要："
echo "  1. 启动 OTEL Collector 和 ES/Kibana（推荐）"
echo "     cd deploy && docker-compose up -d elasticsearch kibana otel-collector"
echo ""
echo "  2. 或者使用 Docker 运行应用，让 OTEL Collector 收集 Docker 日志"
echo ""
read -p "是否启动 FastAPI 服务器测试？(y/N): " -n 1 -r
echo
if [[ $REPLY =~ ^[Yy]$ ]]; then
    echo ""
    echo "检查 OTEL Collector 是否运行..."
    if curl -s http://localhost:4317 > /dev/null 2>&1 || docker ps | grep -q otel-collector; then
        echo "  ✅ 检测到 OTEL Collector 正在运行"
        echo "  注意：日志仍只输出到终端，不会发送到 ES（因为没有 Docker 容器日志）"
        OTLP_ENDPOINT="http://localhost:4317"
    else
        echo "  ⚠️  未检测到 OTEL Collector"
        echo "  日志只会输出到终端，不会发送到 ES"
        OTLP_ENDPOINT="http://localhost:4317"
    fi
    
    echo ""
    echo "启动 FastAPI 服务器在 http://localhost:8888 ..."
    echo "注意：如果看到 metrics 导出错误，这是正常的（可以忽略）"
    # 禁用 metrics 以避免导出错误（本地测试时通常不需要 metrics）
    export OTEL_METRICS_ENABLED=false
    export OTLP_ENDPOINT="$OTLP_ENDPOINT"
    python -m uvicorn test_fastapi_app:app --host 0.0.0.0 --port 8888 &
    UVICORN_PID=$!
    sleep 3
    
    echo ""
    echo "测试接口..."
    curl -s http://localhost:8888/hello
    echo ""
    curl -s http://localhost:8888/user/123
    echo ""
    
    echo ""
    echo "查看日志（终端输出）..."
    echo "  日志已输出到终端，但不会自动发送到 ES"
    echo "  要查看 ES 中的日志，请使用 Docker 方式运行（见 deploy/README.md）"
    
    echo ""
    echo "停止服务器..."
    kill $UVICORN_PID 2>/dev/null || true
    wait $UVICORN_PID 2>/dev/null || true
fi

# ==========================================
# 步骤 11：测试 Flask 服务器（可选）
# ==========================================
echo ""
read -p "是否启动 Flask 服务器测试？(y/N): " -n 1 -r
echo
if [[ $REPLY =~ ^[Yy]$ ]]; then
    echo "启动 Flask 服务器在 http://localhost:5001 ..."
    echo "注意：如果看到 metrics 导出错误，这是正常的（本地测试时没有 OTEL Collector）"
    sed -i '' 's/port=5000/port=5001/' test_flask_app.py
    # 禁用 metrics 以避免导出错误（本地测试时通常不需要 metrics）
    export OTEL_METRICS_ENABLED=false
    FLASK_APP=test_flask_app FLASK_RUN_PORT=5001 FLASK_RUN_HOST=0.0.0.0 python -m flask run &
    FLASK_PID=$!
    sleep 4
    
    echo "测试接口..."
    curl -s http://localhost:5001/hello
    echo ""
    curl -s http://localhost:5001/user/123
    echo ""
    curl -s http://localhost:5001/health
    echo ""
    
    echo "停止服务器..."
    kill $FLASK_PID 2>/dev/null || true
    wait $FLASK_PID 2>/dev/null || true
fi

# ==========================================
# 步骤 12：测试非 FastAPI 服务运行（可选）
# ==========================================
echo ""
read -p "是否运行非 FastAPI 服务测试？(y/N): " -n 1 -r
echo
if [[ $REPLY =~ ^[Yy]$ ]]; then
    echo ""
    echo "运行非 FastAPI 服务（后台服务/脚本）..."
    echo "注意：如果看到 metrics 导出错误，这是正常的（可以忽略）"
    # 禁用 metrics 以避免导出错误
    export OTEL_METRICS_ENABLED=false
    export OTLP_ENDPOINT="${OTLP_ENDPOINT:-http://localhost:4317}"
    
    echo ""
    echo "执行服务主函数..."
    python -c "
import sys
sys.path.insert(0, '.')
import test_non_fastapi_service
print('')
print('=== 运行服务主函数 ===')
test_non_fastapi_service.main()
print('')
print('✅ 服务运行完成')
"
    
    echo ""
    echo "查看日志（终端输出）..."
    echo "  日志已输出到终端，但不会自动发送到 ES"
    echo "  要查看 ES 中的日志，请使用 Docker 方式运行（见 deploy/README.md）"
fi

# ==========================================
# 步骤 13：清理
# ==========================================
echo ""
echo "=========================================="
echo "✅ 测试完成！"
echo "=========================================="
echo ""
echo "重要提示："
echo "  - 本地测试时，日志只输出到终端，不会发送到 ES"
echo "  - 要查看 ES 中的日志，请使用 Docker 方式运行（见 deploy/README.md）"
echo "  - 或参考：本地测试日志说明.md"
echo ""
echo "测试目录: $TEST_DIR"
echo "如需清理，运行: rm -rf $TEST_DIR"
echo ""
read -p "是否清理测试目录？(y/N): " -n 1 -r
echo
if [[ $REPLY =~ ^[Yy]$ ]]; then
    deactivate
    rm -rf "$TEST_DIR"
    echo "✅ 已清理"
else
    echo "测试目录保留在: $TEST_DIR"
    echo "可以手动清理: rm -rf $TEST_DIR"
fi

