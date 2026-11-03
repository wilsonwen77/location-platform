# PLATFORM-T15-DEPLOY-SLICE2B：api-host 本機開發用 image。
#
# Build context 必須是 platform 根（含 pyproject.toml 與 modules/）：
#   docker build -t loc-api-host:dev -f apps/api-host/Dockerfile .
#
# Run（必須提供 env file，image 內不預填密鑰）：
#   docker run --rm --env-file .env -p 8000:8000 loc-api-host:dev
#
# 缺 env 時容器會以 BootstrapError 立即 crash，不以 degraded 服務。

FROM python:3.14-slim

# 非 root 使用者；uid 10001 避開常見真實使用者
RUN groupadd --system --gid 10001 loc \
 && useradd --system --uid 10001 --gid loc --home-dir /app --shell /sbin/nologin loc

WORKDIR /app

# System deps：psycopg3 需要 libpq
RUN apt-get update \
 && apt-get install -y --no-install-recommends libpq5 \
 && rm -rf /var/lib/apt/lists/*

# Python 依賴（版本上限保守避免突變）
RUN pip install --no-cache-dir \
      "fastapi==0.143.0" \
      "pydantic>=2,<3" \
      "sqlalchemy>=2,<3" \
      "alembic>=1.13,<2" \
      "uvicorn[standard]>=0.32,<1" \
      "psycopg[binary]>=3.2,<4"

# Code：api-host src 與 modules
COPY apps/api-host/src /app/src
COPY modules /app/modules

ENV PYTHONPATH=/app/src:/app
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

USER loc:loc
EXPOSE 8000

# uvicorn factory 模式；image 內無 secret，缺 env 必 fail-closed
CMD ["python", "-m", "uvicorn", "api_host.bootstrap:build_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
