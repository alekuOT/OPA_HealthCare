FROM python:3.11-slim

WORKDIR /app

# Installa dipendenze di sistema
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copia requirements e installa dipendenze Python
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copia lo script
COPY generate_bundle.py .

# Le policy vengono montate via volume in /policies

# Esegui lo script
CMD ["python", "-u", "generate_bundle.py"]
