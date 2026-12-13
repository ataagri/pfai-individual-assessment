# One image for the command-line app, the tests and (from session 14) the Streamlit app.
FROM python:3.12-slim

# Print and log output straight away, and keep .pyc files out of the mounted project folder.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# Packages first, so changing the code does not reinstall them on every build.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

CMD ["python", "main.py"]
