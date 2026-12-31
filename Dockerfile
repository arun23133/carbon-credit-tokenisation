FROM python:3.12-slim
WORKDIR /app
COPY carbon_credit ./carbon_credit
COPY web ./web
ENV HOST=0.0.0.0 PORT=8765
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=3s CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/health')"
CMD ["python3", "-m", "carbon_credit.cli", "serve", "--host", "0.0.0.0", "--port", "8765"]
