FROM ccr.ccs.tencentyun.com/library/python:3.11

WORKDIR /app

# Install dependencies
COPY backend/requirements.txt ./backend/
RUN pip install --no-cache-dir --timeout 120 -r backend/requirements.txt -i https://mirrors.cloud.tencent.com/pypi/simple/

# Copy code and data
COPY backend/main.py ./backend/
COPY data/ ./data/

WORKDIR /app/backend

ENV HOST=0.0.0.0
ENV PORT=8000

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
