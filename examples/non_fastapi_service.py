"""
非 FastAPI 项目集成示例 - 后台服务/脚本

这个示例展示如何在 非FastAPI/非Flask 项目中使用 logtrace-sdk：
- 纯 Python 脚本/服务
- 后台任务处理
- 批处理任务
- 定时任务等

运行：
1️⃣ 启动 OTEL Collector + Jaeger（你已有环境就不用）
2️⃣ 运行：
    python examples/non_fastapi_service.py

然后：
- 终端看到 JSON 日志（含 trace_id / span_id）, 无request_id
- Jaeger 里能看到完整 trace
"""

import os
import time
import uuid
from typing import Any

# ====== SDK imports ======
from logtrace.logger import configure_logging, get_logger
from logtrace.telemetry import setup_telemetry, shutdown_telemetry
from logtrace.tracing import trace_method, trace_block, get_tracer, record_exception

# ====== 1️⃣ 初始化日志（ELK / ES 用） ======
configure_logging(
    service_name="demo-backend-service",
    environment=os.getenv("ENVIRONMENT", "dev"),
    enable_opentelemetry=True,
    enable_otel_log_events=True,  # WARNING/ERROR -> Jaeger span event
)

logger = get_logger(__name__)

# ====== 2️⃣ 初始化 OTel（Jaeger / Grafana 用） ======
setup_telemetry(
    service_name="demo-backend-service",
    otlp_endpoint=os.getenv("OTLP_ENDPOINT", "http://localhost:4317"),
    environment=os.getenv("ENVIRONMENT", "dev"),
)

# ====== 3️⃣ 获取 tracer（用于手动创建根 span） ======
tracer = get_tracer(__name__)


# ================== 业务代码开始 ==================


class DataProcessor:
    """数据处理服务示例"""

    @trace_method(attributes={"layer": "service", "component": "data_processor"})
    def process_batch(self, batch_id: str, items: list[dict[str, Any]]) -> dict[str, Any]:
        """
        处理一批数据
        
        使用 @trace_method 装饰器自动创建 span
        """
        logger.info("processing_batch", batch_id=batch_id, item_count=len(items))

        # 使用 trace_block 创建子 span
        with trace_block("validate_items", {"batch_id": batch_id}):
            validated = self._validate_items(items)
            logger.info("items_validated", validated_count=len(validated))

        # 另一个子 span
        with trace_block("transform_items", {"batch_id": batch_id}):
            transformed = self._transform_items(validated)
            logger.info("items_transformed", transformed_count=len(transformed))

        # 关键操作：记录到 Jaeger（使用 otel_event=True）
        logger.info(
            "batch_processed",
            batch_id=batch_id,
            total_items=len(items),
            otel_event=True,  # 这个 info 日志会作为 span event 写入 Jaeger
        )

        return {
            "batch_id": batch_id,
            "processed_count": len(transformed),
            "status": "success",
        }

    def _validate_items(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """验证数据项"""
        time.sleep(0.1)  # 模拟处理时间
        return [item for item in items if item.get("valid", True)]

    def _transform_items(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """转换数据项"""
        time.sleep(0.15)  # 模拟处理时间
        return [{"id": item.get("id"), "value": item.get("value", 0) * 2} for item in items]


class ExternalAPIClient:
    """外部 API 客户端示例"""

    @trace_method(attributes={"layer": "client", "component": "external_api"})
    def fetch_user_data(self, user_id: int) -> dict[str, Any]:
        """
        从外部 API 获取用户数据
        
        这是外部依赖边界，使用 @trace_method 很有价值
        """
        logger.info("fetching_user_data", user_id=user_id)

        # 模拟外部 API 调用
        with trace_block("http_request", {"endpoint": "/api/users", "user_id": user_id}):
            time.sleep(0.2)  # 模拟网络延迟
            # 这里可以是实际的 HTTP 请求
            # response = httpx.get(f"https://api.example.com/users/{user_id}")

        data = {"id": user_id, "name": f"User {user_id}", "email": f"user{user_id}@example.com"}

        logger.info("user_data_fetched", user_id=user_id, otel_event=True)
        return data


def process_single_task(task_id: str) -> None:
    """
    处理单个任务
    
    这个函数展示了如何手动创建根 span（因为没有 HTTP 框架自动创建）
    """
    # 手动创建根 span
    with tracer.start_as_current_span("process_task") as span:
        # 添加 span 属性
        span.set_attribute("task.id", task_id)
        span.set_attribute("task.type", "single")

        logger.info("task_started", task_id=task_id)

        try:
            # 业务逻辑
            with trace_block("task_work", {"task_id": task_id}):
                time.sleep(0.1)
                logger.info("task_work_done", task_id=task_id)

            # 成功完成
            logger.info("task_completed", task_id=task_id, otel_event=True)
            span.set_attribute("task.status", "success")

        except Exception as e:
            # 错误会自动记录到 span
            logger.error("task_failed", task_id=task_id, error=str(e), exc_info=True)
            span.set_attribute("task.status", "error")
            record_exception(span, e)
            raise


def main():
    """主函数 - 模拟服务入口"""
    # 为整个流程创建根 span
    with tracer.start_as_current_span("service_run") as root_span:
        root_span.set_attribute("service.name", "demo-backend-service")
        root_span.set_attribute("run.id", str(uuid.uuid4()))

        logger.info("service_started", otel_event=True)

        # 示例 1: 使用服务类（带装饰器）
        processor = DataProcessor()
        batch_data = [
            {"id": 1, "value": 10, "valid": True},
            {"id": 2, "value": 20, "valid": True},
            {"id": 3, "value": 30, "valid": False},
        ]
        result = processor.process_batch("batch-001", batch_data)
        logger.info("batch_result", result=result)

        # 示例 2: 调用外部 API
        api_client = ExternalAPIClient()
        user_data = api_client.fetch_user_data(123)
        logger.info("user_data_received", user_data=user_data)

        # 示例 3: 处理单个任务
        process_single_task("task-001")

        logger.info("service_completed", otel_event=True)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        logger.info("service_interrupted")
    finally:
        # 优雅关闭 telemetry
        shutdown_telemetry()
        logger.info("service_shutdown")

