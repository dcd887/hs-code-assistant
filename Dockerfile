FROM python:3.11-slim

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir --timeout 120 -r requirements.txt -i https://mirrors.cloud.tencent.com/pypi/simple/

# Copy code
COPY main.py .

# Copy data files
COPY hs_codes.json hs_codes_full.json hs4_descriptions.json ./data/

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
