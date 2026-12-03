FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8000
WORKDIR /app
RUN useradd --create-home --uid 10001 spark
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=spark:spark app app
COPY --chown=spark:spark scripts scripts
COPY --chown=spark:spark migrations migrations
COPY --chown=spark:spark alembic.ini ./
USER spark
EXPOSE 8000
CMD ["python", "-m", "scripts.deploy"]
