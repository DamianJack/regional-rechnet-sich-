# WoodMiles web version: the desktop app's pages served to any browser.
#   docker build -t woodmiles .
#   docker run -p 8080:8080 -e ORS_API_KEY=your_key woodmiles      ->  http://localhost:8080
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080 \
    WOODMILES_HOME=/home/app/woodmiles

RUN useradd --create-home app
WORKDIR /app

COPY requirements-web.txt .
RUN pip install --no-cache-dir -r requirements-web.txt

COPY woodmiles/ woodmiles/
COPY ui/ ui/
COPY assets/ assets/
COPY data/reference/ data/reference/
COPY data/inputs/ data/inputs/
COPY data/cache/ data/cache/
COPY woodmiles_desktop.py woodmiles_web.py ./

USER app
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request,os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/healthz')"
CMD ["python", "woodmiles_web.py"]
