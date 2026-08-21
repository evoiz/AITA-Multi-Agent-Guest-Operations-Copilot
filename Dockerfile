# The image installs with pip from requirements.txt rather than recreating the
# conda environment: conda images are an order of magnitude larger, and both
# environments installing from the same requirements files is what keeps them
# from drifting. Conda is for the developer's machine; this is for the server.

FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Requirements first: this layer stays cached until dependencies actually
# change, so editing a module does not reinstall everything.
COPY requirements.txt ./
RUN python -m pip install --upgrade pip \
    && python -m pip install -r requirements.txt

COPY src ./src
# Migrations and the seed script ship with the image, so the `migrate` service
# can bring an empty database all the way to a demoable state.
COPY alembic.ini ./
COPY alembic ./alembic
COPY scripts ./scripts

# `src` is imported from the working directory — there is no installed
# distribution, which is why /app is both WORKDIR and the import root.
RUN groupadd --gid 1000 app \
    && useradd --uid 1000 --gid app --no-create-home app \
    && chown -R app:app /app

USER app

EXPOSE 8000

CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
