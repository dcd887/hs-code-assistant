FROM python:3.11-slim

# 冷启动优化：预编译字节码 + 精简 uvicorn 启动参数
ENV PYTHONDONTWRITEBYTECODE=0 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir --timeout 120 --prefer-binary -r requirements.txt -i https://mirrors.cloud.tencent.com/pypi/simple/

COPY main.py .
COPY hs_codes.json hs_codes_full.json hs4_descriptions.json ./data/

# 把 main.py 与依赖都编译成 .pyc：冷启动省掉现场编译（实测可省 200-500ms）
RUN python -m compileall -q /app /usr/local/lib/python3.11

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", \
     "--no-access-log", "--loop", "asyncio", "--http", "h11"]
