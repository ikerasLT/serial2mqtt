## Purpose
This file is used to steer development agents

The project is a Python application that acts as a bridge between serial devices and MQTT brokers. The app is called `serial2mqtt`.
It allows users to connect serial devices (like sensors, controllers, etc.) to an MQTT broker, enabling communication and data exchange between the devices and other systems that support MQTT.
It allows 2 way communication between serial devices and MQTT brokers, meaning it can both send data from serial devices to the MQTT broker and receive commands from the MQTT broker to send to the serial devices.
It is designed to be modular and easily extendable, allowing for the addition of new features and functionality in the future.
It is intended to be used as a Home Assistant Add-on, but can also be run as a standalone application.
It is designed to be run on a Raspberry Pi, but can also be run on any other Linux-based system.

## Directory structure
the root directory to work with is serial2mqtt. Ignore any other modules imported into IDE 

## Project structure
This project is based on python 3.9

Dependencies managed by pip

Confirm any dependency change with the user

## Component documentation


## Coding standards
- Follow PEP 8 for Python code style
- Use type hints for function signatures
- Use f-strings for string formatting
- Use docstrings for all public functions and classes
- Use snake_case for function and variable names
- Use CamelCase for class names
- Use 4 spaces for indentation
- Avoid using global variables
- Use logging instead of print statements for debugging and information output
- 

## Testing
- Not yet implemented

