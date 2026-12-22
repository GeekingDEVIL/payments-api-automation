FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /tests
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --upgrade pip && pip install .
COPY tests ./tests
COPY allure ./allure
COPY config ./config
ENTRYPOINT ["pytest"]
CMD ["-n", "4"]
