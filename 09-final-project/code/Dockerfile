FROM python:3.12-slim
WORKDIR /app

RUN pip install --no-cache-dir openai chromadb fastapi uvicorn
COPY . .

# 构建镜像时就建好索引，嵌入模型（约 80MB）也一并下载进镜像，容器启动不再联网下载
RUN python rag.py

EXPOSE 8000
# 容器编排系统据此判断实例是否健康；/api/health 不调模型，只看服务活着没有
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health')"

# 多个 worker 时会话必须放到 Redis 等外部存储，否则请求落到不同 worker 就丢历史
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
