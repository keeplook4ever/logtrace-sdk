FROM python:3.11-slim

WORKDIR /app

# 基础依赖
RUN pip install --no-cache-dir -U pip

# 把整个仓库复制进去（包含 src/ 与 examples/）
COPY . /app

# 通过ARG指定要安装的依赖
# 可选值: fastapi, flask, none
ARG EXAMPLE_TYPE=fastapi

# 根据示例类型安装依赖
RUN if [ "$EXAMPLE_TYPE" = "fastapi" ]; then \
        pip install --no-cache-dir -e ".[fastapi]"; \
    elif [ "$EXAMPLE_TYPE" = "flask" ]; then \
        pip install --no-cache-dir -e . && \
        pip install --no-cache-dir flask; \
    else \
        pip install --no-cache-dir -e .; \
    fi

# 安装 ES 日志发送所需的依赖
RUN pip install --no-cache-dir requests

# 通过ARG指定要运行的命令（默认值在docker-compose中覆盖）
ARG RUN_COMMAND
CMD ${RUN_COMMAND}

