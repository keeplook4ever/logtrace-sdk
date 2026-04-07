"""
Flask 应用集成示例

这个示例展示如何在 Flask 项目中使用 logtrace-sdk：
- Flask 应用
- 手动创建请求 span（Flask 没有自动 instrumentation）
- 使用装饰器和上下文管理器

运行：
1️⃣ 安装依赖：
    pip install flask

2️⃣ 启动 OTEL Collector + Jaeger（你已有环境就不用）

3️⃣ 运行：
    python examples/flask_app.py

4️⃣ 访问：
    http://localhost:5000/hello
    http://localhost:5000/user/123

然后：
- 终端看到 JSON 日志（含 trace_id / span_id）
- Jaeger 里能看到完整 trace
"""

import os
import time
import uuid
from functools import wraps

from flask import Flask, request, jsonify

# ====== SDK imports ======
from logtrace.logger import configure_logging, get_logger
from logtrace.telemetry import setup_telemetry, shutdown_telemetry
from logtrace.tracing import trace_method, trace_block, get_tracer, add_span_attributes, record_exception

# ====== 1️⃣ 初始化日志（ELK / ES 用） ======
configure_logging(
    service_name="demo-flask-app",
    environment=os.getenv("ENVIRONMENT", "dev"),
    enable_opentelemetry=True,
    enable_otel_log_events=True,  # WARNING/ERROR -> Jaeger span event
)

logger = get_logger(__name__)

# ====== 2️⃣ 初始化 OTel（Jaeger / Grafana 用） ======
setup_telemetry(
    service_name="demo-flask-app",
    otlp_endpoint=os.getenv("OTLP_ENDPOINT", "http://localhost:4317"),
    environment=os.getenv("ENVIRONMENT", "dev"),
)

# ====== 3️⃣ 获取 tracer（用于手动创建请求 span） ======
tracer = get_tracer(__name__)

# ====== 4️⃣ 创建 Flask App ======
app = Flask(__name__)


def flask_request_trace():
    """
    Flask 请求追踪装饰器
    
    为每个 Flask 路由自动创建根 span
    """
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            # 提取或生成 request_id
            request_id = request.headers.get("X-Request-ID") or f"req_{uuid.uuid4()}"
            
            # 创建根 span（相当于 FastAPI 的自动 instrumentation）
            span_name = f"{request.method} {request.path}"
            with tracer.start_as_current_span(span_name) as span:
                # 添加请求属性
                add_span_attributes(
                    span,
                    request_id=request_id,
                    http_method=request.method,
                    http_route=request.path,
                    http_url=str(request.url),
                    client_ip=request.remote_addr,
                    user_agent=request.headers.get("User-Agent"),
                )
                
                # 绑定 request_id 到日志上下文
                from structlog.contextvars import bind_contextvars
                bind_contextvars(request_id=request_id)
                
                try:
                    # 执行路由处理函数
                    result = func(*args, **kwargs)
                    
                    # 添加响应状态码（如果是 Response 对象）
                    if hasattr(result, "status_code"):
                        span.set_attribute("http.status_code", result.status_code)
                        add_span_attributes(span, http_status_code=result.status_code)
                    
                    logger.info("request_completed", path=request.path, method=request.method)
                    return result
                    
                except Exception as e:
                    # 记录异常
                    logger.error("request_failed", path=request.path, error=str(e), exc_info=True)
                    record_exception(span, e)
                    span.set_attribute("http.status_code", 500)
                    raise
        
        return wrapper
    return decorator


# ================== 业务代码开始 ==================


@app.route("/hello", methods=["GET"])
@flask_request_trace()
def hello():
    """简单的 hello 接口"""
    logger.info("hello_api_called", event_type="hello")
    
    # 手动创建子 span
    with trace_block("slow-work", {"task": "demo"}):
        time.sleep(0.2)
    
    return jsonify({"msg": "hello world"})


class UserService:
    """用户服务示例"""
    
    @trace_method(attributes={"layer": "service", "component": "user_service"})
    def get_user(self, user_id: int) -> dict:
        """获取用户信息"""
        logger.info("get_user_start", user_id=user_id)
        
        # 模拟数据库查询
        with trace_block("db_query", {"table": "users", "user_id": user_id}):
            time.sleep(0.1)
            # 这里可以是实际的数据库查询
            # user = db.query(User).filter_by(id=user_id).first()
        
        user_data = {"id": user_id, "name": f"User {user_id}", "email": f"user{user_id}@example.com"}
        
        logger.info("get_user_done", user_id=user_id, otel_event=True)
        return user_data


user_service = UserService()


@app.route("/user/<int:user_id>", methods=["GET"])
@flask_request_trace()
def get_user(user_id: int):
    """获取用户接口"""
    logger.info("api_get_user", user_id=user_id)
    
    user = user_service.get_user(user_id)
    
    logger.info("api_get_user_done", user=user)
    return jsonify(user)


@app.route("/health", methods=["GET"])
@flask_request_trace()
def health():
    """健康检查接口"""
    return jsonify({"status": "healthy"})


if __name__ == "__main__":
    try:
        logger.info("flask_app_starting", port=5000)
        app.run(host="0.0.0.0", port=5000, debug=False)
    except KeyboardInterrupt:
        logger.info("flask_app_interrupted")
    finally:
        shutdown_telemetry()
        logger.info("flask_app_shutdown")

