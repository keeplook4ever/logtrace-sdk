"""
Minimal example app using logtrace-sdk.

Run:

1️⃣ 启动 OTEL Collector + Jaeger（你已有环境就不用）
2️⃣ 运行：
    uvicorn examples.fastapi_app:app --reload --port 8000

3️⃣ 访问：
    http://localhost:8000/hello
    http://localhost:8000/user/123

然后：
- 终端看到 JSON 日志（含 trace_id / span_id）
- Jaeger 里能看到完整 trace
"""

from fastapi import FastAPI
from fastapi.middleware import Middleware
import time
import os

# ====== SDK imports ======
from logtrace.logger import configure_logging, get_logger
from logtrace.telemetry import setup_telemetry
from logtrace.integrations.fastapi import instrument_fastapi, RequestContextMiddleware
from logtrace.tracing import trace_method, trace_block

# ====== 1️⃣ 初始化日志（输出 JSON 到 stdout，由 OTEL Collector 收集） ======
configure_logging(
    service_name="demo-fastapi",
    environment="dev",
)

logger = get_logger(__name__)

# ====== 2️⃣ 初始化 OTel（Jaeger / Grafana 用） ======
setup_telemetry(
    service_name="demo-fastapi",
    otlp_endpoint=os.getenv("OTLP_ENDPOINT", "http://localhost:4317"),
)


def register_middlewares():
    """注册中间件
    
    业务方可以在这里添加自定义中间件，中间件的执行顺序与列表顺序一致。
    注意：RequestContextMiddleware 应该放在最前面，以便为后续中间件提供请求上下文。
    
    如果需要自定义 RequestContextMiddleware 的参数，可以这样：
        Middleware(
            RequestContextMiddleware,
            enable_opentelemetry=True,
            enable_sentry=False,
            response_request_id_header="X-Request-ID",
        )
    """
    return [
        Middleware(RequestContextMiddleware),  # 请求上下文中间件，提供 request_id 和日志上下文
        # 可以在这里添加其他中间件，例如：
        # Middleware(AuthMiddleware),  # 鉴权中间件
        # Middleware(CorsMiddleware),  # CORS 中间件
    ]


# ====== 3️⃣ 创建 FastAPI App ======
app = FastAPI(
    title="logtrace-sdk demo",
    middleware=register_middlewares(),  # 注册中间件
)

# 自动 FastAPI span（请求级）
instrument_fastapi(app)


# ================== 业务代码开始 ==================


@app.get("/hello")
async def hello():
    logger.info("hello_api_called", event_type="hello")

    # 手动 step span
    with trace_block("slow-work", {"task": "demo"}):
        time.sleep(0.2)

    return {"msg": "hello world"}


# Service 层示例
class UserService:

    @trace_method(attributes={"layer": "service"})
    async def get_user(self, user_id: int):
        logger.info("get_user_start", user_id=user_id)

        with trace_block("db_query", {"table": "users", "operation": "select"}):
            time.sleep(0.1)

        return {"id": user_id, "name": "colin"}


user_service = UserService()


@app.get("/user/{user_id}")
async def get_user(user_id: int):
    logger.info("api_get_user", user_id=user_id)

    user = await user_service.get_user(user_id)

    logger.info("api_get_user_done", user=user)
    return user


@app.get("/error")
async def error_test():
    logger.info("error_test_start")
    try:
        raise ValueError("Test error")
    except Exception as e:
        logger.error("error_test_failed", error=str(e), exc_info=True)
        raise