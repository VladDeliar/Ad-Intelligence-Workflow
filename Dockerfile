FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# За замовчуванням — офлайн-демо; перевизначається в docker-compose / CLI.
CMD ["python", "main.py", "--once", "--mock"]
