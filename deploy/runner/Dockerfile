FROM amazon/aws-cli@sha256:41136f00f52927ed439e226cae8893eb76c0748444a9dae3ce27a6821977727a AS cli
FROM python:3.14.6-slim@sha256:7bec7ddcddeff7975d6ba9b4be7dd6f6b2f55e7491539145e2978f7f97ce9144
COPY --from=cli /usr/local/aws-cli /usr/local/aws-cli
COPY bin/terraform /usr/local/bin/terraform
COPY providers /opt/providers
COPY service /opt/service
COPY entry.py contract.py samples.py terraform.rc build.json /opt/runner/
ENV PATH="/usr/local/aws-cli/v2/current/bin:${PATH}" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp
USER 10000:10000
WORKDIR /work
ENTRYPOINT ["/usr/local/bin/python", "/opt/runner/entry.py"]
