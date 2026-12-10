FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home study
COPY --chown=study:study . .
RUN mkdir -p instance && chown study:study instance
USER study
EXPOSE 8000
CMD ["sh","-c","exec gunicorn --bind 0.0.0.0:${PORT:-8000} --workers 2 --threads 4 'src.web:create_app()'"]
