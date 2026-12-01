FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV KILNFIRE_DB=/data/kilnfire.db
RUN mkdir -p /data
EXPOSE 12640
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "12640"]
