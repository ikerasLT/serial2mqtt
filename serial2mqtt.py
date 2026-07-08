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
    # retain so entities survive HA/broker restarts (discovery is deduped for the addon's lifetime)
    response = mqtt_client.publish(topic, json.dumps(autodiscovery), retain=True)
    logger.info("Sent autodiscovery to topic: %s: %s", topic, autodiscovery)
    autodiscovery_sent.append(channel)

# send mqtt data
def send_data(channel, value):
    topic = f"{mqtt_topic_prefix}/{channel}/state"
    # strings go raw — json.dumps would add literal quotes and break HA state matching
    payload = value if isinstance(value, str) else json.dumps(value)
    # retain so the first state after discovery isn't lost and values survive HA restarts
    response = mqtt_client.publish(topic, payload, qos=0, retain=True) # TODO: remove qos=0 once fixed in firmware
    logger.info("Sent data to topic: %s, %s", topic, value)

def parse_log_message(data: str) -> tuple:
    """Parse log messages in format LOG::{LOG_LEVEL}::log message"""
    if data.startswith("LOG::"):
        parts = data.split("::", 2)
        if len(parts) == 3:
            log_level = parts[1].upper()
            log_message = parts[2]
            return log_level, log_message
    return None, None

def send_log_to_homeassistant(log_level: str, log_message: str):
    """Process log message from serial device using Python logging"""
    # Map log levels to Python logging levels
    level_mapping = {
        'DEBUG': logging.DEBUG,
        'INFO': logging.INFO,
        'WARNING': logging.WARNING,
        'WARN': logging.WARNING,
        'ERROR': logging.ERROR,
        'CRITICAL': logging.CRITICAL,
        'FATAL': logging.CRITICAL
    }

    python_level = level_mapping.get(log_level, logging.INFO)

    # Log the message from the serial device with appropriate level
    logger.log(python_level, "Serial device: %s", log_message)

def read_serial():
    """Read data from the serial port with better error handling."""
    try:
        if ser.in_waiting > 0:
            line = ser.readline().decode('utf-8', errors='ignore').strip()
            if line and len(line) > 1:  # Ignore single characters that might be noise
                logger.debug("Received line: %s", line)
                return line
        return None
    except UnicodeDecodeError:
        logger.warning("Failed to decode serial data, skipping")
        # Clear the buffer to prevent continuous errors
        ser.reset_input_buffer()
        return None
    except Exception as e:
        logger.error("Error reading from serial: %s", e)
        return None

# Track consecutive non-JSON messages to prevent spam
consecutive_non_json_count = 0
MAX_CONSECUTIVE_NON_JSON = 5

# main loop
while True:
    try:
        data = read_serial()
        if data:
            # Check if it's a log message first
            log_level, log_message = parse_log_message(data)
            if log_level and log_message:
                # Handle log message
                send_log_to_homeassistant(log_level, log_message)
                consecutive_non_json_count = 0  # Reset counter on valid message
            else:
                # Handle regular sensor data
                try:
                    channel, autodiscovery, value = parse_data(data)
                    send_autodiscovery(channel, autodiscovery)
                    send_data(channel, value)
                    consecutive_non_json_count = 0  # Reset counter on valid JSON
                except json.JSONDecodeError:
                    consecutive_non_json_count += 1

                    # Only log first few non-JSON messages to prevent spam
                    if consecutive_non_json_count <= MAX_CONSECUTIVE_NON_JSON:
                        logger.warning("Received non-JSON data that's not a log message: %s", data)
                    elif consecutive_non_json_count == MAX_CONSECUTIVE_NON_JSON + 1:
                        logger.warning("Suppressing further non-JSON warnings to prevent spam. Clearing serial buffer.")
                        ser.reset_input_buffer()  # Clear buffer to stop the loop

                    # If we have too many consecutive non-JSON messages, take a longer break
                    if consecutive_non_json_count > MAX_CONSECUTIVE_NON_JSON:
                        time.sleep(1)  # Longer sleep to let the serial device recover

    except Exception as e:
        logger.error("Error in main loop: %s", e)
        consecutive_non_json_count = 0

    time.sleep(0.1)  # Reduced sleep time for better responsiveness
