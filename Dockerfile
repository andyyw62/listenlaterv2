FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
COPY static static
ENV LISTEN_LATER_DB=/data/listenlater.sqlite3
RUN useradd --create-home appuser && mkdir /data && chown appuser:appuser /data
USER appuser
EXPOSE 8000
CMD ["uvicorn", "app:APP", "--host", "0.0.0.0", "--port", "8000"]
