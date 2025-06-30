import json
import logging
import os
import time

import serial
import paho.mqtt.client as mqtt

# TODO: Better handle discovery messages
# TODO: Add Birth and Will messages

# setup logging
logging.basicConfig(level=logging.INFO,  # or DEBUG for more detail TODO: add config option
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler()
    ])
logger = logging.getLogger(__name__)

logger.info("Starting serial2mqtt...")


# establish a serial connection
usb_port = os.getenv('USB_PORT', '/dev/ttyUSB0')
baud_rate = int(os.getenv('BAUD_RATE', 115200))

logger.info("Connecting to Serial on Port: %s,at Baud Rate: %d", usb_port, baud_rate)
ser = serial.Serial(usb_port, baud_rate)

# MQTT subscription channels - read from Home Assistant addon config
subscribe_to_channels_env = os.getenv('SUBSCRIBE_TO_CHANNELS', '[]')
try:
    subscribed_channels = json.loads(subscribe_to_channels_env) if subscribe_to_channels_env else []
except json.JSONDecodeError:
    logger.warning("Failed to parse subscribe_to_channels config, using empty list")
    subscribed_channels = []

logger.info("Configured subscription channels: %s", subscribed_channels)

# MQTT callback functions
def on_connect(client, userdata, flags, rc):
    """Callback for when the client receives a CONNACK response from the server."""
    if rc == 0:
        logger.info("Connected to MQTT Broker successfully")
        # Subscribe to all channels in subscribed_channels
        for channel in subscribed_channels:
            client.subscribe(channel)
            logger.info("Subscribed to channel: %s", channel)
    else:
        logger.error("Failed to connect to MQTT Broker, return code %d", rc)

def on_message(client, userdata, msg):
    """Callback for when a PUBLISH message is received from the server."""
    channel = msg.topic
    message = msg.payload.decode('utf-8')
    logger.info("Received MQTT message from %s: %s", channel, message)

    # Send message to serial
    send_to_serial(channel, message)

def send_to_serial(channel: str, message: str):
    """Send a formatted message to the serial port."""
    try:
        formatted_message = f"{channel}: {message}\n"
        ser.write(formatted_message.encode('utf-8'))
        logger.info("Sent to serial: %s", formatted_message.strip())
    except Exception as e:
        logger.error("Error sending to serial: %s", e)

# establish a mqtt connection
mqtt_broker = os.getenv('MQTT_BROKER', "your_mqtt_broker_ip")
mqtt_port = int(os.getenv('MQTT_PORT', 1883))
mqtt_user = os.getenv('MQTT_USER', "mqtt_user")
mqtt_password = os.getenv('MQTT_PASSWORD', "mqtt_password")
mqtt_topic_prefix = os.getenv('MQTT_TOPIC_PREFIX', "homeassistant/sensor/esp")
mqtt_client = mqtt.Client('serial2mqtt')
mqtt_client.username_pw_set(mqtt_user, mqtt_password)
mqtt_client.on_connect = on_connect
mqtt_client.on_message = on_message
mqtt_client.on_disconnect = lambda client, userdata, rc: logger.error("Disconnected from MQTT Broker: %s", rc)

logger.info("Connecting to MQTT Broker: %s, Port: %d", mqtt_broker, mqtt_port)
mqtt_client.connect(mqtt_broker, mqtt_port, 60)
mqtt_client.loop_start()  # Start the MQTT loop in a separate thread

autodiscovery_sent = []

def read_serial():
    """Read data from the serial port."""
    try:
        line = ser.readline().decode('utf-8').strip()
        logger.info("Received line: %s", line)
        return line if line else None
    except Exception as e:
        logger.error("Error reading from serial: %s", e)
        return None


def parse_channel(payload):
    return payload.get("unique_id")


def parse_autodiscovery(payload, channel):
    del payload['value']
    del payload['retain']

    payload['origin'] = {
        "name": "serial2mqtt",
    }
    payload['state_topic'] = f"{mqtt_topic_prefix}/{channel}/state"

    payload['device']['identifiers'] = [payload['device']['ids']] # TODO: remove once fixed in firmware
    payload['qos'] = 0

    return payload


def parse_value(payload):
    return payload.get("value")


def parse_data(data):
    payload = json.loads(data)
    value = parse_value(payload)
    channel = parse_channel(payload)
    autodiscovery = parse_autodiscovery(payload, channel)

    return channel, autodiscovery, value

# send mqtt autodiscovery
def send_autodiscovery(channel, autodiscovery):
    if channel in autodiscovery_sent:
        logger.info("Autodiscovery already sent for channel: %s", channel)
        return

    topic = f"{mqtt_topic_prefix}/{channel}/config"
    response = mqtt_client.publish(topic, json.dumps(autodiscovery))
    logger.info("Sent autodiscovery to topic: %s: %s", topic, autodiscovery)
    autodiscovery_sent.append(channel)

# send mqtt data
def send_data(channel, value):
    topic = f"{mqtt_topic_prefix}/{channel}/state"
    response = mqtt_client.publish(topic, json.dumps(value), qos=0) # TODO: remove qos=0 once fixed in firmware
    logger.info("Sent data to topic: %s, %s", topic, value)

# main loop
while True:
    try:
        if ser.in_waiting > 0:
            data = read_serial()
            if data:
                channel, autodiscovery, value = parse_data(data)
                send_autodiscovery(channel, autodiscovery)
                send_data(channel, value)

    except Exception as e:
        logger.error("Error: %s", e)

    time.sleep(1)