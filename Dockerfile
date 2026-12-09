FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY api.py dashboard.py ./
COPY data/statistics.json data/statistics.json
COPY .streamlit .streamlit
COPY results/api-*_stats.csv results/
