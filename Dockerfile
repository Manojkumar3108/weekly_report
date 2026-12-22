# Weekly SandMan report API (Flask) - app.py on port 5000
FROM python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MPLBACKEND=Agg \
    TZ=Asia/Kolkata

WORKDIR /app

# fonts used by the PDF (Segoe UI is Windows-only: Open Sans / Noto Sans are its fallbacks in report_pdf.py)
RUN apt-get update \
 && apt-get install -y --no-install-recommends fonts-open-sans fonts-noto-core tzdata \
 && rm -rf /var/lib/apt/lists/*

# python packages + the chromium that playwright uses to print the PDF
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
 && playwright install --with-deps chromium

# code (.env, data/, results/ and keys/ are NOT copied: see .dockerignore)
COPY . .
RUN mkdir -p data results keys

EXPOSE 5000
CMD ["python", "app.py"]
