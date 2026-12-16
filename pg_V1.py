import os
import time
import queue
import threading
import tkinter as tk
from tkinter import messagebox

import serial
from PIL import Image, ImageTk


# ============================================================
# HORIZONTAL SPINBOX
# ============================================================

class HorizontalSpinbox(tk.Frame):

    def __init__(
        self,
        parent,
        from_=0,
        to=100,
        step=1,
        width=4,
        wrap=False,
        on_change=None,
        **kwargs
    ):
        super().__init__(parent, **kwargs)

        self.from_ = from_
        self.to = to
        self.step = step
        self.wrap = wrap
        self.on_change = on_change

        self.var = tk.IntVar(value=from_)

        tk.Button(
            self,
            text="▲",
            font=("Arial", 18, "bold"),
            command=self.increment,
            width=1
        ).pack(side="left")

        self.entry = tk.Entry(
            self,
            textvariable=self.var,
            width=width,
            font=("Arial", 22, "bold"),
            justify="center",
            state="readonly"
        )

        self.entry.pack(side="left")

        tk.Button(
            self,
            text="▼",
            font=("Arial", 18, "bold"),
            command=self.decrement,
            width=1
        ).pack(side="left")

    def changed(self):

        if self.on_change:
            self.on_change()

    def increment(self):

        value = self.var.get() + self.step

        if value > self.to:
            value = self.from_ if self.wrap else self.to

        self.var.set(value)
        self.changed()

    def decrement(self):

        value = self.var.get() - self.step

        if value < self.from_:
            value = self.to if self.wrap else self.from_

        self.var.set(value)
        self.changed()

    def get(self):
        return self.var.get()

    def set(self, value):

        self.var.set(
            max(
                self.from_,
                min(self.to, int(value))
            )
        )


# ============================================================
# MAIN APPLICATION
# ============================================================

class TankMonitorApp(tk.Tk):

    SW, SH = 1280, 800

    CX = SW // 2
    CY = SH // 2

    SERIAL_PORT = "/dev/ttyUSB1"
    BAUD_RATE = 115200

    SETTINGS_LENGTH = 20

    SAVE_TIMEOUT = 5000

    # Settings indices belonging to each page

    PAGE_INDICES = {

        "tank": [0, 1, 2],

        "time": [3, 4, 5, 6],

        "mist": [8, 9, 10, 11],

        "temperature": [13, 14],

        "rain": [15, 16, 17, 18]
    }

    def __init__(self):

        super().__init__()

        self.title("Terrarium Monitoring System")

        self.geometry(
            f"{self.SW}x{self.SH}+0+0"
        )

        self.resizable(False, False)

        self.configure(bg="#007d9b")

        # ====================================================
        # SERIAL COMMUNICATION
        # ====================================================

        self.ser = None

        self.serial_running = True

        self.serial_queue = queue.Queue()

        self.serial_write_lock = threading.Lock()

        # ====================================================
        # SETTINGS
        # ====================================================

        self.settings = [0] * self.SETTINGS_LENGTH

        self.settings[0] = 40
        self.settings[1] = 5
        self.settings[2] = 35

        self.settings[13] = 27
        self.settings[14] = 22

        self.settings_received = False

        # Pages modified locally

        self.dirty_pages = set()

        # Only one pending save is allowed

        self.pending_save = None

        # Save status for individual pages

        self.save_status = {

            "tank": "READY",
            "time": "READY",
            "mist": "READY",
            "rain": "READY",
            "temperature": "READY"
        }

        self.save_timeout_id = None

        # Prevent programmatic updates marking pages dirty

        self.loading_settings = False

        # ====================================================
        # LIVE VALUES
        # ====================================================

        self.ro_tank_var = tk.StringVar(value="0 cm")

        self.drain_tank_var = tk.StringVar(value="0 cm")

        self.chlorine_tank_var = tk.StringVar(value="0 cm")

        self.pump_status_var = tk.StringVar(value="Pump: OFF")

        self.temp_value = tk.StringVar(value="0°C")

        self.clock_var = tk.StringVar(value="--:--:--")

        self.connection_var = tk.StringVar(
            value="ESP32: DISCONNECTED"
        )

        self.time_status_var = tk.StringVar(value="OFF")

        self.cycle_status_var = tk.StringVar(value="OFF")

        self.rain_status_var = tk.StringVar(value="OFF")

        # ====================================================
        # PAGE NAVIGATION
        # ====================================================

        self.pages = []

        self.current_page = 0

        self._start_x = None

        # ====================================================
        # BACKGROUND IMAGE
        # ====================================================

        image_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "bagima.png"
        )

        try:

            bg = Image.open(image_path).resize(
                (self.SW, self.SH)
            )

            self.bg_heading = ImageTk.PhotoImage(bg)

        except Exception as exc:

            print(
                "Background image could not be loaded:",
                exc
            )

            self.bg_heading = None

        self.page_container = tk.Frame(
            self,
            bg="#007d9b"
        )

        self.page_container.pack(
            fill="both",
            expand=True
        )

        # ====================================================
        # BUILD PAGES
        # ====================================================

        self.pages = [

            self.page_heading(),

            self.page_tanks(),

            self.page_time(),

            self.page_mist_rain(),

            self.page_temperature()
        ]

        self.pages[0].pack(
            fill="both",
            expand=True
        )

        self.enable_swipe()

        self.load_settings_into_widgets(self.settings)

        # ====================================================
        # SERIAL READER THREAD
        # ====================================================

        threading.Thread(
            target=self.serial_listener,
            daemon=True
        ).start()

        self.after(
            100,
            self.process_serial_queue
        )

        self.protocol(
            "WM_DELETE_WINDOW",
            self.on_close
        )

    # ========================================================
    # MARK PAGE AS MODIFIED
    # ========================================================

    def mark_page_dirty(self, page):

        if self.loading_settings:
            return

        self.dirty_pages.add(page)

        self.save_status[page] = "UNSAVED"

        print(
            f"{page.upper()} settings modified locally"
        )

    # ========================================================
    # PAGE NAVIGATION
    # ========================================================

    def show_page(self, index):

        if 0 <= index < len(self.pages):

            if index != self.current_page:

                self.pages[
                    self.current_page
                ].pack_forget()

                self.current_page = index

                self.pages[
                    self.current_page
                ].pack(
                    fill="both",
                    expand=True
                )

    def enable_swipe(self):

        self.bind(
            "<ButtonPress-1>",
            self._swipe_start
        )

        self.bind(
            "<ButtonRelease-1>",
            self._swipe_end
        )

    def _swipe_start(self, event):

        self._start_x = event.x_root

    def _swipe_end(self, event):

        if self._start_x is None:
            return

        dx = event.x_root - self._start_x

        self._start_x = None

        if dx > 150:

            self.show_page(
                self.current_page - 1
            )

        elif dx < -150:

            self.show_page(
                self.current_page + 1
            )

    def add_background(self, canvas):

        if self.bg_heading is not None:

            canvas.create_image(
                0,
                0,
                image=self.bg_heading,
                anchor="nw"
            )

        else:

            canvas.configure(
                bg="#007d9b"
            )

    # ========================================================
    # PAGE 1: HEADING
    # ========================================================

    def page_heading(self):

        frame = tk.Frame(
            self.page_container,
            bg="#007d9b"
        )

        canvas = tk.Canvas(
            frame,
            highlightthickness=0
        )

        canvas.pack(
            fill="both",
            expand=True
        )

        self.add_background(canvas)

        canvas.create_text(
            self.CX + 5,
            self.CY + 5,
            text="TERRARIUM",
            fill="black",
            font=("Arial Black", 80)
        )

        canvas.create_text(
            self.CX,
            self.CY,
            text="TERRARIUM",
            fill="white",
            font=("Arial Black", 80)
        )

        canvas.create_text(
            self.CX,
            730,
            text="Swipe left or right to navigate",
            fill="white",
            font=("Arial", 18)
        )

        return frame

    # ========================================================
    # PAGE 2: TANK LEVELS
    # ========================================================

    def page_tanks(self):

        frame = tk.Frame(
            self.page_container,
            bg="#007d9b"
        )

        canvas = tk.Canvas(
            frame,
            highlightthickness=0
        )

        canvas.pack(
            fill="both",
            expand=True
        )

        self.add_background(canvas)

        positions = [

            self.SW // 4,

            self.SW // 2,

            3 * self.SW // 4
        ]

        names = [

            "RO TANK",

            "DRAIN TANK",

            "CHLORINE TANK"
        ]

        variables = [

            self.ro_tank_var,

            self.drain_tank_var,

            self.chlorine_tank_var
        ]

        colors = [

            "#DAA520",

            "#388E3C",

            "#D32F2F"
        ]

        for x, name, variable, color in zip(
            positions,
            names,
            variables,
            colors
        ):

            canvas.create_rectangle(
                x - 120,
                80,
                x + 120,
                260,
                fill=color,
                outline=""
            )

            canvas.create_text(
                x,
                110,
                text=name,
                fill="white",
                font=("Arial", 22, "bold")
            )

            canvas.create_window(
                x,
                190,
                window=tk.Label(
                    canvas,
                    textvariable=variable,
                    fg="white",
                    bg=color,
                    font=("Arial", 36, "bold")
                )
            )

        self.pump_lbl = tk.Label(
            canvas,
            textvariable=self.pump_status_var,
            fg="red",
            bg="#007d9b",
            font=("Arial", 32, "bold")
        )

        canvas.create_window(
            self.CX,
            315,
            window=self.pump_lbl
        )

        canvas.create_window(
            self.CX,
            365,
            window=tk.Label(
                canvas,
                textvariable=self.connection_var,
                fg="white",
                bg="#007d9b",
                font=("Arial", 18, "bold")
            )
        )

        canvas.create_rectangle(
            60,
            420,
            self.SW - 60,
            700,
            outline="white",
            width=3
        )

        canvas.create_text(
            self.CX,
            450,
            text="TANK SETTINGS",
            fill="white",
            font=("Arial", 26, "bold")
        )

        # HIGH

        canvas.create_text(
            self.SW // 4,
            520,
            text="HIGH",
            fill="white",
            font=("Arial", 22, "bold")
        )

        self.entry_high = HorizontalSpinbox(
            canvas,
            0,
            50,
            wrap=True,
            on_change=lambda: self.mark_page_dirty("tank")
        )

        canvas.create_window(
            self.SW // 4,
            570,
            window=self.entry_high
        )

        # LOW

        canvas.create_text(
            self.CX,
            520,
            text="LOW",
            fill="white",
            font=("Arial", 22, "bold")
        )

        self.entry_low = HorizontalSpinbox(
            canvas,
            0,
            50,
            wrap=True,
            on_change=lambda: self.mark_page_dirty("tank")
        )

        canvas.create_window(
            self.CX,
            570,
            window=self.entry_low
        )

        # DESIRED RO

        canvas.create_text(
            3 * self.SW // 4,
            520,
            text="DESIRED RO",
            fill="white",
            font=("Arial", 22, "bold")
        )

        self.entry_desired = HorizontalSpinbox(
            canvas,
            0,
            50,
            wrap=True,
            on_change=lambda: self.mark_page_dirty("tank")
        )

        canvas.create_window(
            3 * self.SW // 4,
            570,
            window=self.entry_desired
        )

        # SAVE BUTTON

        self.btn_save_tank = tk.Button(
            frame,
            text="SAVE SETTINGS",
            bg="#28a745",
            fg="white",
            font=("Arial", 20, "bold"),
            command=self.send_thresholds_to_esp
        )

        self.btn_save_tank.place(
            x=self.CX - 120,
            y=630
        )

        return frame

    # ========================================================
    # PAGE 3: TIME SETTINGS
    # ========================================================

    def page_time(self):

        frame = tk.Frame(
            self.page_container,
            bg="#007d9b"
        )

        canvas = tk.Canvas(
            frame,
            highlightthickness=0
        )

        canvas.pack(
            fill="both",
            expand=True
        )

        self.add_background(canvas)

        canvas.create_text(
            self.CX,
            70,
            text="TIME OF THE DAY",
            fill="white",
            font=("Arial", 42, "bold")
        )

        self.current_time_lbl = tk.Label(
            canvas,
            textvariable=self.clock_var,
            font=("Arial", 60, "bold"),
            fg="red",
            bg="#007d9b"
        )

        canvas.create_window(
            self.CX,
            210,
            window=self.current_time_lbl
        )

        canvas.create_text(
            self.CX - 300,
            340,
            text="ON TIME",
            fill="white",
            font=("Arial", 28, "bold")
        )

        canvas.create_text(
            self.CX - 400,
            370,
            text="HH",
            fill="white",
            font=("Arial", 16, "bold")
        )

        canvas.create_text(
            self.CX - 200,
            370,
            text="MM",
            fill="white",
            font=("Arial", 16, "bold")
        )

        self.time_on_h = HorizontalSpinbox(
            canvas,
            0,
            23,
            wrap=True,
            on_change=lambda: self.mark_page_dirty("time")
        )

        self.time_on_m = HorizontalSpinbox(
            canvas,
            0,
            59,
            wrap=True,
            on_change=lambda: self.mark_page_dirty("time")
        )

        canvas.create_window(
            self.CX - 400,
            410,
            window=self.time_on_h
        )

        canvas.create_text(
            self.CX - 300,
            410,
            text=":",
            fill="white",
            font=("Arial", 32, "bold")
        )

        canvas.create_window(
            self.CX - 200,
            410,
            window=self.time_on_m
        )

        canvas.create_text(
            self.CX + 280,
            340,
            text="OFF TIME",
            fill="white",
            font=("Arial", 28, "bold")
        )

        canvas.create_text(
            self.CX + 180,
            370,
            text="HH",
            fill="white",
            font=("Arial", 16, "bold")
        )

        canvas.create_text(
            self.CX + 380,
            370,
            text="MM",
            fill="white",
            font=("Arial", 16, "bold")
        )

        self.time_off_h = HorizontalSpinbox(
            canvas,
            0,
            23,
            wrap=True,
            on_change=lambda: self.mark_page_dirty("time")
        )

        self.time_off_m = HorizontalSpinbox(
            canvas,
            0,
            59,
            wrap=True,
            on_change=lambda: self.mark_page_dirty("time")
        )

        canvas.create_window(
            self.CX + 180,
            410,
            window=self.time_off_h
        )

        canvas.create_text(
            self.CX + 280,
            410,
            text=":",
            fill="white",
            font=("Arial", 32, "bold")
        )

        canvas.create_window(
            self.CX + 380,
            410,
            window=self.time_off_m
        )

        # SAVE BUTTON

        self.btn_save_time = tk.Button(
            frame,
            text="SAVE TIME",
            bg="#28a745",
            fg="white",
            font=("Arial", 22, "bold"),
            command=self.save_time_settings
        )

        self.btn_save_time.place(
            x=self.CX - 100,
            y=520
        )

        canvas.create_text(
            self.CX - 90,
            650,
            text="STATUS",
            fill="white",
            font=("Arial", 36, "bold")
        )

        canvas.create_text(
            self.CX + 30,
            645,
            text=":",
            fill="white",
            font=("Arial", 32, "bold")
        )

        self.time_status_lbl = tk.Label(
            canvas,
            textvariable=self.time_status_var,
            font=("Arial", 36, "bold"),
            fg="red",
            bg="#007d9b"
        )

        canvas.create_window(
            self.CX + 100,
            650,
            window=self.time_status_lbl
        )

        return frame

    # ========================================================
    # PAGE 4: MIST AND RAIN
    # ========================================================

    def page_mist_rain(self):

        frame = tk.Frame(
            self.page_container,
            bg="#007d9b"
        )

        canvas = tk.Canvas(
            frame,
            highlightthickness=0
        )

        canvas.pack(
            fill="both",
            expand=True
        )

        self.add_background(canvas)

        # ----------------------------------------------------
        # MIST CONTROLLER
        # ----------------------------------------------------

        mx1, mx2, my1 = 80, 580, 120

        canvas.create_text(
            (mx1 + mx2) // 2,
            my1 + 40,
            text="MIST CONTROLLER",
            font=("Arial", 32, "bold"),
            fill="white"
        )

        canvas.create_text(
            (mx1 + mx2) // 2,
            my1 + 110,
            text="ON DURATION",
            fill="white",
            font=("Arial", 22)
        )

        self.mist_on_min = HorizontalSpinbox(
            canvas,
            0,
            120,
            wrap=True,
            on_change=lambda: self.mark_page_dirty("mist")
        )

        self.mist_on_sec = HorizontalSpinbox(
            canvas,
            0,
            59,
            wrap=True,
            on_change=lambda: self.mark_page_dirty("mist")
        )

        canvas.create_window(
            mx1 + 150,
            my1 + 190,
            window=self.mist_on_min
        )

        canvas.create_text(
            mx1 + 150,
            my1 + 150,
            text="MM",
            fill="white",
            font=("Arial", 18)
        )
        canvas.create_text(
            self.CX - 320,
            305,
            text=":",
            fill="white",
            font=("Arial", 32, "bold")
        )

        canvas.create_window(
            mx1 + 330,
            my1 + 190,
            window=self.mist_on_sec
        )

        canvas.create_text(
            mx1 + 330,
            my1 + 150,
            text="SS",
            fill="white",
            font=("Arial", 18)
        )

        canvas.create_text(
            (mx1 + mx2) // 2,
            my1 + 260,
            text="OFF DURATION",
            fill="white",
            font=("Arial", 22)
        )

        self.mist_off_min = HorizontalSpinbox(
            canvas,
            0,
            120,
            wrap=True,
            on_change=lambda: self.mark_page_dirty("mist")
        )

        self.mist_off_sec = HorizontalSpinbox(
            canvas,
            0,
            59,
            wrap=True,
            on_change=lambda: self.mark_page_dirty("mist")
        )

        canvas.create_window(
            mx1 + 150,
            my1 + 340,
            window=self.mist_off_min
        )

        canvas.create_text(
            mx1 + 150,
            my1 + 300,
            text="MM",
            fill="white",
            font=("Arial", 18)
        )
        canvas.create_text(
            self.CX - 320,
            458,
            text=":",
            fill="white",
            font=("Arial", 32, "bold")
        )
        

        canvas.create_window(
            mx1 + 330,
            my1 + 340,
            window=self.mist_off_sec
        )

        canvas.create_text(
            mx1 + 330,
            my1 + 300,
            text="SS",
            fill="white",
            font=("Arial", 18)
        )

        self.mist_status_lbl = tk.Label(
            canvas,
            textvariable=self.cycle_status_var,
            fg="white",
            bg="#007d9b",
            font=("Arial", 18, "bold")
        )

        canvas.create_window(
            (mx1 + mx2) // 2,
            my1 + 420,
            window=self.mist_status_lbl
        )

        # MIST SAVE BUTTON

        self.btn_save_mist = tk.Button(
            frame,
            text="SAVE MIST",
            bg="#28a745",
            fg="white",
            font=("Arial", 16, "bold"),
            command=self.save_mist
        )

        self.btn_save_mist.place(
            x=mx1 + 190,
            y=my1 + 500
        )

        # ----------------------------------------------------
        # RAIN CONTROLLER
        # ----------------------------------------------------

        rx1, rx2, ry1 = 700, 1200, 120

        canvas.create_text(
            (rx1 + rx2) // 2,
            ry1 + 40,
            text="RAIN CONTROLLER",
            font=("Arial", 32, "bold"),
            fill="white"
        )

        canvas.create_text(
            (rx1 + rx2) // 2,
            ry1 + 110,
            text="ON DURATION",
            fill="white",
            font=("Arial", 22)
        )

        self.rain_on_min = HorizontalSpinbox(
            canvas,
            0,
            120,
            wrap=True,
            on_change=lambda: self.mark_page_dirty("rain")
        )

        self.rain_on_sec = HorizontalSpinbox(
            canvas,
            0,
            59,
            wrap=True,
            on_change=lambda: self.mark_page_dirty("rain")
        )

        canvas.create_window(
            rx1 + 150,
            ry1 + 190,
            window=self.rain_on_min
        )

        canvas.create_text(
            rx1 + 150,
            ry1 + 150,
            text="MM",
            fill="white",
            font=("Arial", 18)
        )
        canvas.create_text(
            self.CX + 300,
            305,
            text=":",
            fill="white",
            font=("Arial", 32, "bold")
        )

        canvas.create_window(
            rx1 + 330,
            ry1 + 190,
            window=self.rain_on_sec
        )

        canvas.create_text(
            rx1 + 330,
            ry1 + 150,
            text="SS",
            fill="white",
            font=("Arial", 18)
        )

        canvas.create_text(
            (rx1 + rx2) // 2,
            ry1 + 260,
            text="OFF DURATION",
            fill="white",
            font=("Arial", 22)
        )

        self.rain_off_min = HorizontalSpinbox(
            canvas,
            0,
            120,
            wrap=True,
            on_change=lambda: self.mark_page_dirty("rain")
        )

        self.rain_off_sec = HorizontalSpinbox(
            canvas,
            0,
            59,
            wrap=True,
            on_change=lambda: self.mark_page_dirty("rain")
        )

        canvas.create_window(
            rx1 + 150,
            ry1 + 340,
            window=self.rain_off_min
        )

        canvas.create_text(
            rx1 + 150,
            ry1 + 300,
            text="MM",
            fill="white",
            font=("Arial", 18)
        )
        canvas.create_text(
            self.CX + 300,
            458,
            text=":",
            fill="white",
            font=("Arial", 32, "bold")
        )
        
        canvas.create_window(
            rx1 + 330,
            ry1 + 340,
            window=self.rain_off_sec
        )

        canvas.create_text(
            rx1 + 330,
            ry1 + 300,
            text="SS",
            fill="white",
            font=("Arial", 18)
        )

        self.rain_status_lbl = tk.Label(
            canvas,
            textvariable=self.rain_status_var,
            fg="white",
            bg="#007d9b",
            font=("Arial", 18, "bold")
        )

        canvas.create_window(
            (rx1 + rx2) // 2,
            ry1 + 420,
            window=self.rain_status_lbl
        )

        # RAIN SAVE BUTTON

        self.btn_save_rain = tk.Button(
            frame,
            text="SAVE RAIN",
            bg="#28a745",
            fg="white",
            font=("Arial", 16, "bold"),
            command=self.save_rain
        )

        self.btn_save_rain.place(
            x=rx1 + 190,
            y=ry1 + 500
        )

        return frame

    # ========================================================
    # PAGE 5: TEMPERATURE
    # ========================================================

    def page_temperature(self):

        frame = tk.Frame(
            self.page_container,
            bg="#007d9b"
        )

        canvas = tk.Canvas(
            frame,
            highlightthickness=0
        )

        canvas.pack(
            fill="both",
            expand=True
        )

        self.add_background(canvas)

        canvas.create_text(
            self.CX,
            120,
            text="TEMPERATURE",
            fill="white",
            font=("Arial", 36, "bold")
        )

        canvas.create_window(
            self.CX,
            220,
            window=tk.Label(
                canvas,
                textvariable=self.temp_value,
                fg="black",
                bg="#007d9b",
                font=("Arial", 64, "bold")
            )
        )

        canvas.create_text(
            self.CX - 200,
            350,
            text="HIGH TEMP",
            fill="white",
            font=("Arial", 24, "bold")
        )

        self.temp_high = HorizontalSpinbox(
            canvas,
            0,
            40,
            wrap=True,
            on_change=lambda: self.mark_page_dirty("temperature")
        )

        self.temp_high.set(27)

        canvas.create_window(
            self.CX - 200,
            420,
            window=self.temp_high
        )

        canvas.create_text(
            self.CX + 200,
            350,
            text="LOW TEMP",
            fill="white",
            font=("Arial", 24, "bold")
        )

        self.temp_low = HorizontalSpinbox(
            canvas,
            0,
            40,
            wrap=True,
            on_change=lambda: self.mark_page_dirty("temperature")
        )

        self.temp_low.set(22)

        canvas.create_window(
            self.CX + 200,
            420,
            window=self.temp_low
        )

        # TEMPERATURE SAVE BUTTON

        self.btn_save_temperature = tk.Button(
            frame,
            text="SAVE",
            bg="#28a745",
            fg="white",
            font=("Arial", 20, "bold"),
            command=self.save_temperature_settings
        )

        self.btn_save_temperature.place(
            x=self.CX - 50,
            y=550
        )

        return frame

    # ========================================================
    # LOAD SETTINGS INTO WIDGETS
    # ========================================================

    def load_settings_into_widgets(self, values):

        if len(values) != self.SETTINGS_LENGTH:
            return

        self.loading_settings = True

        try:

            self.entry_high.set(values[0])
            self.entry_low.set(values[1])
            self.entry_desired.set(values[2])

            self.time_on_h.set(values[3])
            self.time_on_m.set(values[4])
            self.time_off_h.set(values[5])
            self.time_off_m.set(values[6])

            self.mist_on_min.set(values[8])
            self.mist_on_sec.set(values[9])
            self.mist_off_min.set(values[10])
            self.mist_off_sec.set(values[11])

            self.temp_high.set(values[13])
            self.temp_low.set(values[14])

            self.rain_on_min.set(values[15])
            self.rain_on_sec.set(values[16])
            self.rain_off_min.set(values[17])
            self.rain_off_sec.set(values[18])

        finally:

            self.loading_settings = False

    # ========================================================
    # COLLECT ALL SETTINGS FROM ALL PAGES
    # ========================================================

    def collect_all_settings(self):

        values = list(self.settings)

        # TANK

        values[0] = self.entry_high.get()
        values[1] = self.entry_low.get()
        values[2] = self.entry_desired.get()

        # TIME

        values[3] = self.time_on_h.get()
        values[4] = self.time_on_m.get()
        values[5] = self.time_off_h.get()
        values[6] = self.time_off_m.get()

        # MIST

        values[8] = self.mist_on_min.get()
        values[9] = self.mist_on_sec.get()
        values[10] = self.mist_off_min.get()
        values[11] = self.mist_off_sec.get()

        # TEMPERATURE

        values[13] = self.temp_high.get()
        values[14] = self.temp_low.get()

        # RAIN

        values[15] = self.rain_on_min.get()
        values[16] = self.rain_on_sec.get()
        values[17] = self.rain_off_min.get()
        values[18] = self.rain_off_sec.get()

        # VALIDATE

        for index, value in enumerate(values):

            if not isinstance(value, int):

                raise ValueError(
                    f"Invalid setting at index {index}"
                )

            if not 0 <= value <= 255:

                raise ValueError(
                    f"Setting {index} must be between 0 and 255"
                )

        return values

    # ========================================================
    # SEND SETTINGS
    # ========================================================

    def send_settings(self, page):

        # Do not allow another save while one is pending

        if self.pending_save is not None:

            pending_page = self.pending_save["page"]

            messagebox.showwarning(
                "Save in progress",
                f"Please wait for {pending_page.upper()} "
                "settings confirmation."
            )

            return

        try:

            # Collect latest values from every page

            values = self.collect_all_settings()

            # Full 20-byte settings frame

            frame = bytes(
                [ord("{")] + values + [ord("}")]
            )

        except (ValueError, TypeError) as exc:

            messagebox.showerror(
                "Invalid settings",
                str(exc)
            )

            return

        # Send to ESP32

        if not self.send_to_esp32(frame):

            self.save_status[page] = "FAILED"

            messagebox.showwarning(
                "ESP32 disconnected",
                "Settings could not be sent."
            )

            return

        # Store pending page and snapshot

        self.pending_save = {

            "page": page,

            "values": list(values),

            "indices": list(
                self.PAGE_INDICES[page]
            )
        }

        self.save_status[page] = "WAITING"

        print("--------------------------------")

        print(
            "SAVING PAGE:",
            page.upper()
        )

        print(
            "SETTINGS SENT:",
            values
        )

        print(
            "WAITING FOR ESP32 CONFIRMATION"
        )

        print("--------------------------------")

        # Start timeout

        self.save_timeout_id = self.after(
            self.SAVE_TIMEOUT,
            self.save_confirmation_timeout
        )

    # ========================================================
    # SAVE CONFIRMATION TIMEOUT
    # ========================================================

    def save_confirmation_timeout(self):

        if self.pending_save is None:
            return

        page = self.pending_save["page"]

        print(
            f"{page.upper()} confirmation timeout"
        )

        self.save_status[page] = "FAILED"

        self.pending_save = None

        self.save_timeout_id = None

        messagebox.showwarning(
            "Confirmation timeout",
            f"ESP32 did not confirm {page.upper()} settings.\n"
            "Check the ESP32 communication."
        )

    # ========================================================
    # INDIVIDUAL SAVE BUTTON FUNCTIONS
    # ========================================================

    def send_thresholds_to_esp(self):

        self.send_settings("tank")

    def save_time_settings(self):

        self.send_settings("time")

    def save_mist(self):

        self.send_settings("mist")

    def save_rain(self):

        self.send_settings("rain")

    def save_temperature_settings(self):

        self.send_settings("temperature")

    # ========================================================
    # SERIAL WRITE
    # ========================================================

    def send_to_esp32(self, payload):

        with self.serial_write_lock:

            try:

                if self.ser is None or not self.ser.is_open:

                    print("ESP32 is not connected.")

                    return False

                self.ser.write(payload)

                self.ser.flush()

                print(
                    "Sent to ESP32:",
                    payload.hex(" ").upper()
                )

                return True

            except (serial.SerialException, OSError) as exc:

                print(
                    "Serial write error:",
                    exc
                )

                return False

    # ========================================================
    # SERIAL READ THREAD
    # ========================================================

    def serial_listener(self):

        buffer = bytearray()

        while self.serial_running:

            if self.ser is None or not self.ser.is_open:

                try:

                    with self.serial_write_lock:

                        if self.ser is None or not self.ser.is_open:

                            self.ser = serial.Serial(
                                self.SERIAL_PORT,
                                self.BAUD_RATE,
                                timeout=0.2
                            )

                    buffer.clear()

                    self.serial_queue.put(
                        ("connection", True)
                    )

                    print(
                        "Connected to ESP32 on",
                        self.SERIAL_PORT
                    )

                except (serial.SerialException, OSError) as exc:

                    self.serial_queue.put(
                        ("connection", False)
                    )

                    print(
                        "Waiting for ESP32:",
                        exc
                    )

                    time.sleep(2)

                    continue

            try:

                incoming = self.ser.read(
                    self.ser.in_waiting or 1
                )

                if not incoming:
                    continue

                buffer.extend(incoming)

                while buffer:

                    start_positions = [

                        pos for pos in (

                            buffer.find(b"<"),

                            buffer.find(b"{"),

                            buffer.find(b"[")

                        ) if pos >= 0
                    ]

                    if not start_positions:

                        buffer.clear()

                        break

                    start = min(start_positions)

                    if start:

                        del buffer[:start]

                    # ----------------------------------------
                    # RTC AND STATUS FRAMES
                    # ----------------------------------------

                    if buffer[0] == ord("<"):

                        if len(buffer) < 2:
                            break

                        # Ignore debug messages

                        if buffer[1] == ord(" "):

                            end = buffer.find(b">")

                            if end < 0:

                                if len(buffer) > 100:
                                    buffer.clear()

                                break

                            del buffer[:end + 1]

                            continue

                        # RTC FRAME

                        if buffer[1] == ord("T"):

                            frame_length = 6

                            if len(buffer) < frame_length:
                                break

                            frame = bytes(
                                buffer[:frame_length]
                            )

                            del buffer[:frame_length]

                            if frame[5] == ord(">"):

                                hour = frame[2]

                                minute = frame[3]

                                second = frame[4]

                                if (

                                    hour <= 23

                                    and minute <= 59

                                    and second <= 59

                                ):

                                    self.serial_queue.put(
                                        (
                                            "rtc",
                                            (
                                                hour,
                                                minute,
                                                second
                                            )
                                        )
                                    )

                            else:

                                print(
                                    "Invalid RTC frame:",
                                    frame.hex(" ")
                                )

                            continue

                        # STATUS FRAME

                        frame_length = 10

                        if len(buffer) < frame_length:
                            break

                        frame = bytes(
                            buffer[:frame_length]
                        )

                        del buffer[:frame_length]

                        if frame[9] == ord(">"):

                            self.serial_queue.put(
                                (
                                    "status",
                                    bytes(frame[1:9])
                                )
                            )

                        else:

                            print(
                                "Invalid status frame:",
                                frame.hex(" ")
                            )

                        continue

                    # ----------------------------------------
                    # SETTINGS FRAME
                    # ----------------------------------------

                    if buffer[0] == ord("{"):

                        frame_length = self.SETTINGS_LENGTH + 2

                        if len(buffer) < frame_length:
                            break

                        frame = bytes(
                            buffer[:frame_length]
                        )

                        del buffer[:frame_length]

                        if frame[-1] == ord("}"):

                            self.serial_queue.put(
                                (
                                    "settings",
                                    list(frame[1:-1])
                                )
                            )

                        else:

                            print(
                                "Invalid settings frame:",
                                frame.hex(" ")
                            )

                        continue

                    # ----------------------------------------
                    # TITLE FRAME
                    # ----------------------------------------

                    if buffer[0] == ord("["):

                        end = buffer.find(b"]")

                        if end < 0:

                            if len(buffer) > 100:
                                buffer.clear()

                            break

                        title = bytes(
                            buffer[1:end]
                        ).decode(
                            "ascii",
                            errors="ignore"
                        )

                        del buffer[:end + 1]

                        self.serial_queue.put(
                            ("title", title)
                        )

                        continue

            except (serial.SerialException, OSError) as exc:

                print(
                    "Serial read error:",
                    exc
                )

                try:

                    with self.serial_write_lock:

                        if self.ser:
                            self.ser.close()

                        self.ser = None

                except Exception:
                    pass

                self.serial_queue.put(
                    ("connection", False)
                )

                time.sleep(1)

    # ========================================================
    # PROCESS RECEIVED DATA
    # ========================================================

    def process_serial_queue(self):

        try:

            while True:

                message_type, data = (
                    self.serial_queue.get_nowait()
                )

                if message_type == "connection":

                    self.connection_var.set(

                        "ESP32: CONNECTED"

                        if data

                        else "ESP32: DISCONNECTED"
                    )

                elif message_type == "rtc":

                    hour, minute, second = data

                    self.clock_var.set(
                        f"{hour:02d}:{minute:02d}:{second:02d}"
                    )

                    print(
                        f"RTC received: "
                        f"{hour:02d}:{minute:02d}:{second:02d}"
                    )

                elif message_type == "status":

                    self.update_live_status(data)

                elif message_type == "settings":

                    self.update_received_settings(data)

                elif message_type == "title":

                    print(
                        "ESP32 title:",
                        data
                    )

        except queue.Empty:

            pass

        if self.serial_running:

            self.after(
                100,
                self.process_serial_queue
            )

    # ========================================================
    # LIVE STATUS
    # ========================================================

    def update_live_status(self, data):

        if len(data) != 8:
            return

        ro_level = data[0]

        drain_level = data[1]

        chlorine_level = data[2]

        timer_status = data[3]

        cycle_status = data[4]

        pump_status = data[5]

        rain_status = data[6]

        temperature = data[7]

        self.ro_tank_var.set(
            f"{ro_level} cm"
        )

        self.drain_tank_var.set(
            f"{drain_level} cm"
        )

        self.chlorine_tank_var.set(
            f"{chlorine_level} cm"
        )

        self.temp_value.set(
            f"{temperature}°C"
        )

        self.pump_status_var.set(

            "Pump: ON"

            if pump_status

            else "Pump: OFF"
        )

        self.pump_lbl.config(

            fg="green"

            if pump_status

            else "red"
        )

        self.time_status_var.set(

            "ON"

            if timer_status

            else "OFF"
        )

        self.time_status_lbl.config(

            fg="green"

            if timer_status

            else "red"
        )

        self.cycle_status_var.set(

            "MIST/CYCLE: ON"

            if cycle_status

            else "MIST/CYCLE: OFF"
        )

        self.rain_status_var.set(

            "RAIN: ON"

            if rain_status

            else "RAIN: OFF"
        )

    # ========================================================
    # UPDATE RECEIVED SETTINGS
    # ========================================================

    def update_received_settings(self, values):

        if len(values) != self.SETTINGS_LENGTH:

            print(
                "Incorrect settings frame length:",
                len(values)
            )

            return

        # Store latest ESP32 settings

        self.settings = list(values)

        self.settings_received = True

        print(
            "Settings received from ESP32:",
            values
        )

        # --------------------------------------------
        # CHECK PENDING SAVE CONFIRMATION
        # --------------------------------------------

        if self.pending_save is not None:

            page = self.pending_save["page"]

            expected_values = self.pending_save["values"]

            indices = self.pending_save["indices"]

            confirmed = all(

                values[index] == expected_values[index]

                for index in indices
            )

            if confirmed:

                print(
                    f"{page.upper()} SETTINGS SAVE CONFIRMED"
                )

                self.save_status[page] = "SAVED"

                self.dirty_pages.discard(page)

                self.pending_save = None

                if self.save_timeout_id is not None:

                    self.after_cancel(
                        self.save_timeout_id
                    )

                    self.save_timeout_id = None

        # --------------------------------------------
        # UPDATE ONLY NON-DIRTY PAGES
        # --------------------------------------------

        self.loading_settings = True

        try:

            if "tank" not in self.dirty_pages:

                self.entry_high.set(values[0])

                self.entry_low.set(values[1])

                self.entry_desired.set(values[2])

            if "time" not in self.dirty_pages:

                self.time_on_h.set(values[3])

                self.time_on_m.set(values[4])

                self.time_off_h.set(values[5])

                self.time_off_m.set(values[6])

            if "mist" not in self.dirty_pages:

                self.mist_on_min.set(values[8])

                self.mist_on_sec.set(values[9])

                self.mist_off_min.set(values[10])

                self.mist_off_sec.set(values[11])

            if "temperature" not in self.dirty_pages:

                self.temp_high.set(values[13])

                self.temp_low.set(values[14])

            if "rain" not in self.dirty_pages:

                self.rain_on_min.set(values[15])

                self.rain_on_sec.set(values[16])

                self.rain_off_min.set(values[17])

                self.rain_off_sec.set(values[18])

        finally:

            self.loading_settings = False

    # ========================================================
    # CLEAN SHUTDOWN
    # ========================================================

    def on_close(self):

        self.serial_running = False

        if self.save_timeout_id is not None:

            try:

                self.after_cancel(
                    self.save_timeout_id
                )

            except tk.TclError:
                pass

            self.save_timeout_id = None

        try:

            with self.serial_write_lock:

                if self.ser and self.ser.is_open:

                    self.ser.close()

                self.ser = None

        except Exception as exc:

            print(
                "Error closing serial port:",
                exc
            )

        self.destroy()


# ============================================================
# RUN APPLICATION
# ============================================================

if __name__ == "__main__":

    app = TankMonitorApp()

    app.mainloop()
