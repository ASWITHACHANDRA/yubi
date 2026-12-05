FROM python:3.11.9-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY pyproject.toml README.md SUBMISSION.md ./
COPY data/ ./data/
COPY src/ ./src/
COPY tests/ ./tests/

RUN python -m unittest discover -s tests -v

CMD ["python", "-m", "src.main"]
