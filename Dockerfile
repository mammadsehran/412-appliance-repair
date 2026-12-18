# Docker image for the site (used on the Hetzner server, see HETZNER.md).
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt gunicorn
COPY . .
RUN useradd -u 1000 -m app && mkdir -p /app/data && chown -R app:app /app
USER app
# WSGI_APP is set per site in docker-compose.yml (module:callable).
ENV WSGI_APP=wsgi:application
EXPOSE 8000
CMD ["sh", "-c", "exec gunicorn -b 0.0.0.0:8000 -w 2 --access-logfile - \"$WSGI_APP\""]
