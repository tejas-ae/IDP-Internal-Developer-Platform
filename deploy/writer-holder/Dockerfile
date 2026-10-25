FROM python:3.14.6-slim@sha256:7bec7ddcddeff7975d6ba9b4be7dd6f6b2f55e7491539145e2978f7f97ce9144
WORKDIR /opt/idp
COPY requirements.txt /opt/idp/requirements.txt
RUN python -m venv /opt/idp/.venv && /opt/idp/.venv/bin/pip install --no-cache-dir --require-hashes -r /opt/idp/requirements.txt
COPY src /opt/idp/src
COPY scripts /opt/idp/scripts
COPY deploy /opt/idp/deploy
COPY build.json /opt/idp/build.json
ENV PYTHONPATH=/opt/idp/src:/opt/idp/scripts PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp AWS_CONFIG_FILE=/dev/null AWS_SHARED_CREDENTIALS_FILE=/dev/null AWS_EC2_METADATA_DISABLED=true
USER 10000:10000
ENTRYPOINT ["/opt/idp/.venv/bin/python", "/opt/idp/scripts/writer_holder.py"]
