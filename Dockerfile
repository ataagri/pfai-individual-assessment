# One image for the Streamlit app, the command-line app and the tests.
FROM python:3.12-slim

# Print and log output straight away, and keep .pyc files out of the mounted project folder.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# Packages first, so changing the code does not reinstall them on every build.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8501

# The web app is the default; "docker compose run --rm app python main.py" runs the CLI.
# 0.0.0.0 makes it reachable from outside the container, where Docker publishes the port.
CMD ["streamlit", "run", "streamlit_app.py", "--server.address=0.0.0.0", "--server.port=8501"]
