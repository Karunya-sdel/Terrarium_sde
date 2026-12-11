
import serial
import threading
import time
import logging

# ---------------- SERIAL CONFIGURATION ----------------
SERIAL_PORT = "/dev/ttyUSB1"
BAUD_RATE = 115200

# ---------------- SETTINGS ORDER ----------------
SETTINGS_ORDER = [
    "high_level",
    "low_level",
    "desired_ro",
    "on_hour",
    "on_minute",
    "off_hour",
    "off_minute",
    "time_relay",
    "mist_on_min",
    "mist_on_sec",
    "mist_off_min",
    "mist_off_sec",
    "mist_relay",
    "temp_high",
    "temp_low",
    "rain_on_min",
    "rain_on_sec",
    "rain_off_min",
    "rain_off_sec",
    "rain_relay"
]

# ---------------- DEFAULT SETTINGS ----------------
DEFAULT_SETTINGS = {
    "high_level": 0,
    "low_level": 0,
    "desired_ro": 0,
    "on_hour": 0,
    "on_minute": 0,
    "off_hour": 0,
    "off_minute": 0,
    "time_relay": 0,
    "mist_on_min": 0,
    "mist_on_sec": 0,
    "mist_off_min": 0,
    "mist_off_sec": 0,
    "mist_relay": 0,
    "temp_high": 27,
    "temp_low": 22,
    "rain_on_min": 0,
    "rain_on_sec": 0,
    "rain_off_min": 0,
    "rain_off_sec": 0,
    "rain_relay": 0
}

# ---------------- LOGGING ----------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)


class TerrariumSerial:

    def __init__(self, port=SERIAL_PORT, baudrate=BAUD_RATE):
        self.port = port
        self.baudrate = baudrate
        self.settings_received = False

        self.ser = None
        self.running = False
        self.thread = None

        self.lock = threading.Lock()
        self.buffer = bytearray()

        # Latest received data
        self.status = {}
        self.time_data = {}

        # Start with default settings
        self.settings = DEFAULT_SETTINGS.copy()

    # ------------------------------------------------
    # CONNECT
    # ------------------------------------------------
    def connect(self):
        try:
            self.ser = serial.Serial(
                self.port,
                self.baudrate,
                timeout=0.1
            )

            time.sleep(2)

            self.running = True

            self.thread = threading.Thread(
                target=self.read_loop,
                daemon=True
            )

            self.thread.start()

            logging.info("Connected to ESP32: %s", self.port)
            return True

        except serial.SerialException as e:
            logging.error("Serial connection error: %s", e)
            return False

    # ------------------------------------------------
    # DISCONNECT
    # ------------------------------------------------
    def disconnect(self):
        self.running = False

        if self.thread:
            self.thread.join(timeout=2)

        if self.ser and self.ser.is_open:
            self.ser.close()

        logging.info("Serial disconnected")

    # ------------------------------------------------
    # SERIAL READ LOOP
    # ------------------------------------------------
    def read_loop(self):
        while self.running:
            try:
                if self.ser and self.ser.is_open:
                    data = self.ser.read(
                        self.ser.in_waiting or 1
                    )

                    if data:
                        self.buffer.extend(data)
                        self.process_buffer()

            except Exception as e:
                logging.error("Serial read error: %s", e)
                time.sleep(1)

    # ------------------------------------------------
    # FRAME EXTRACTION
    # ------------------------------------------------
    def process_buffer(self):
        while self.buffer:

            valid_starts = (ord("<"), ord("{"))
            start_index = None

            for i, byte in enumerate(self.buffer):
                if byte in valid_starts:
                    start_index = i
                    break

            if start_index is None:
                self.buffer.clear()
                return

            if start_index > 0:
                del self.buffer[:start_index]

            # TIME OR STATUS FRAME
            if self.buffer[0] == ord("<"):

                if len(self.buffer) < 2:
                    return

                # TIME FRAME: <T + 3 bytes + >
                if self.buffer[1] == ord("T"):
                    frame_length = 6

                    if len(self.buffer) < frame_length:
                        return

                    frame = bytes(self.buffer[:frame_length])

                    if frame[-1] == ord(">"):
                        del self.buffer[:frame_length]
                        self.parse_time(frame)
                    else:
                        del self.buffer[0]

                # STATUS FRAME: < + 8 bytes + >
                else:
                    frame_length = 10

                    if len(self.buffer) < frame_length:
                        return

                    frame = bytes(self.buffer[:frame_length])

                    if frame[-1] == ord(">"):
                        del self.buffer[:frame_length]
                        self.parse_status(frame)
                    else:
                        del self.buffer[0]

            # SETTINGS FRAME: { + 20 bytes + }
            elif self.buffer[0] == ord("{"):

                frame_length = 22

                if len(self.buffer) < frame_length:
                    return

                frame = bytes(self.buffer[:frame_length])

                if frame[-1] == ord("}"):
                    del self.buffer[:frame_length]
                    self.parse_settings(frame)
                else:
                    del self.buffer[0]

    # ------------------------------------------------
    # STATUS PARSER
    # ------------------------------------------------
    def parse_status(self, frame):
        data = frame[1:9]

        status = {
            "ro": data[0],
            "drain": data[1],
            "chlorine": data[2],
            "time_relay": data[3],
            "mist_relay": data[4],
            "pump": data[5],
            "rain_relay": data[6],
            "temperature": data[7]
        }

        with self.lock:
            self.status = status

        logging.info("STATUS: %s", status)

    # ------------------------------------------------
    # TIME PARSER
    # ------------------------------------------------
    # ------------------------------------------------
    # TIME PARSER
    # ------------------------------------------------
    def parse_time(self, frame):
        data = frame[2:5]

        hour = data[0]
        minute = data[1]
        second = data[2]

        time_data = {
            "hour": hour,
            "minute": minute,
            "second": second,
            "rtc_time": f"{hour:02d}:{minute:02d}:{second:02d}"
        }

        with self.lock:
            self.time_data = time_data

        logging.info("ESP32 RTC TIME: %s", time_data["rtc_time"])    # ------------------------------------------------
    # SETTINGS PARSER
    # ------------------------------------------------
    def parse_settings(self, frame):
      data = frame[1:21]

      settings = {
          key: data[index]
          for index, key in enumerate(SETTINGS_ORDER)
          }

      with self.lock:
          self.settings = settings
          self.settings_received = True

      logging.info("SETTINGS: %s", settings)
    # ------------------------------------------------
    # GET LATEST DATA
    # ------------------------------------------------
    def get_data(self):
        with self.lock:
            return {
                "status": self.status.copy(),
                "time": self.time_data.copy(),
                "settings": self.settings.copy()
            }

    # ------------------------------------------------
    # SEND BYTES
    # ------------------------------------------------
    def send_bytes(self, data):
        try:
            if self.ser and self.ser.is_open:
                self.ser.write(data)
                self.ser.flush()

                logging.info("TX: %s", data.hex(" "))
                return True

        except Exception as e:
            logging.error("Serial send error: %s", e)

        return False

    # ------------------------------------------------
    # SEND COMPLETE SETTINGS FRAME
    # ------------------------------------------------
    def send_settings(self, values):
        if len(values) != 20:
            logging.error("Settings must contain exactly 20 values")
            return False

        try:
            frame = bytearray()
            frame.append(ord("{"))

            for value in values:
                frame.append(int(value) & 0xFF)

            frame.append(ord("}"))

            return self.send_bytes(bytes(frame))

        except (TypeError, ValueError) as e:
            logging.error("Invalid settings values: %s", e)
            return False

    # ------------------------------------------------
    # UPDATE ONLY SELECTED SETTINGS
    # ------------------------------------------------
    def update_settings(self, partial_settings):

        unknown_keys = set(partial_settings) - set(SETTINGS_ORDER)

        if unknown_keys:
            logging.error("Unknown settings: %s", unknown_keys)
            return False

        try:
            with self.lock:

                if not self.settings_received:
                    logging.warning(
                      "Settings not received from ESP32 yet. Update rejected."
                    )
                    return False

                 # Keep all existing ESP32 settings
                updated_settings = self.settings.copy()

                # Change only the received settings
                for key, value in partial_settings.items():
                    updated_settings[key] = int(value)

                # Build the complete 20-value packet
                values = [
                    updated_settings[key]
                    for key in SETTINGS_ORDER
                ]

                # Send the original ESP32 frame
                success = self.send_settings(values)

                # Update stored settings only after successful send
                if success:
                    self.settings = updated_settings

                return success

        except (TypeError, ValueError) as e:
            logging.error("Settings update error: %s", e)
            return False

    # ------------------------------------------------
    # SEND TIME
    # ------------------------------------------------
    def send_time(self, hour, minute, second):
        frame = bytes([
            ord("<"),
            ord("T"),
            int(hour) & 0xFF,
            int(minute) & 0xFF,
            int(second) & 0xFF,
            ord(">")
        ])

        return self.send_bytes(frame)

    # ------------------------------------------------
    # SEND PAGE TITLE
    # ------------------------------------------------
    def send_title(self, title):
        allowed_titles = [
            "main",
            "tank",
            "time",
            "mist",
            "rain"
        ]

        if title not in allowed_titles:
            logging.error("Invalid title: %s", title)
            return False

        frame = f"[{title}]".encode("ascii")

        return self.send_bytes(frame)


# ----------------------------------------------------
# TEST MODE
# ----------------------------------------------------
if __name__ == "__main__":

    terrarium = TerrariumSerial()

    if terrarium.connect():
        try:
            print("\nSerial communication started.")
            print("Press CTRL+C to stop.\n")

            while True:
                data = terrarium.get_data()

                if data["status"]:
                    print("STATUS:", data["status"])

                print("SETTINGS:", data["settings"])
                time.sleep(2)

        except KeyboardInterrupt:
            print("\nStopping...")

        finally:
            terrarium.disconnect()
