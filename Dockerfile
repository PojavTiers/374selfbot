FROM python:3.10-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# This is the crucial part that starts your bot and the web server
CMD ["python", "main.py"]