# 화면(Vue)을 빌드해서 Django와 한 서버에 올린다.
FROM node:24-slim AS front
WORKDIR /src/front
COPY front/package.json front/package-lock.json ./
RUN npm ci
COPY front/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DJANGO_DEBUG=false DATA_DIR=/data
WORKDIR /src
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY app/ app/
COPY evals/prices.json evals/prices.json
COPY --from=front /src/front/dist front/dist
WORKDIR /src/app
RUN mkdir -p /data && SECRET_KEY=build-only python manage.py collectstatic --noinput
# 로그인 횟수 제한을 메모리에 세고 SQLite를 쓰므로 프로세스는 하나만 띄운다.
CMD ["sh", "-c", "python manage.py migrate --noinput && exec gunicorn config.wsgi --bind 0.0.0.0:${PORT:-8000} --workers 1 --threads 8 --timeout 120"]
