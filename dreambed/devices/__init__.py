"""Device emulators. Each runs as its own process in its own network namespace and speaks the machine's native protocol:

  printer  OctoPrint-compatible REST API over a Marlin-like G-code executor
  cnc      MTConnect agent (HTTP/XML)            plc      Modbus/TCP furnace controller
  lpbf     OPC UA server (laser powder bed)      robot    line-based G-code over TCP
  agv      VDA 5050-style JSON over MQTT         cmm      HTTP inspection cell
  camera, power, env   MQTT/HTTP sensors
"""
