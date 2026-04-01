FROM python:3.11-slim

# Mencegah Python menulis file .pyc (menghemat memori)
ENV PYTHONDONTWRITEBYTECODE=1
# Memastikan output log langsung terkirim ke Cloud Logging tanpa delay
ENV PYTHONUNBUFFERED=1

WORKDIR /workspace

COPY requirements.txt ./

# Upgrade pip (best practice) lalu install dependencies
RUN pip install --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

COPY app ./app

# Set default port (Cloud Run akan menimpa variabel ini secara otomatis di production)
ENV PORT=8080

# Gunakan format shell (tanpa tanda kurung siku []) agar variabel $PORT bisa tereksekusi
CMD uvicorn app.main:app --host 0.0.0.0 --port $PORT