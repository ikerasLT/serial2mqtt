# hassio-addons base-python is tagged by release (13.x/14.x), not Python version
ARG BUILD_FROM=ghcr.io/hassio-addons/base-python:14.0.1
FROM $BUILD_FROM

WORKDIR /app

# pip, not apk: the base image's default python3 is its own build under
# /usr/local, which doesn't see Alpine's py3-* site-packages
# paho-mqtt pinned <2: 2.x changed the Client constructor/callback API
RUN pip3 install --no-cache-dir \
    paho-mqtt==1.6.1 \
    pyserial==3.5

# Copy main script
COPY serial2mqtt.py /app/serial2mqtt.py

COPY run.sh /run.sh
RUN chmod a+x /run.sh

CMD [ "/run.sh" ]
