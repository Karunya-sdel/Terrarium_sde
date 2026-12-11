from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from serial_manager import TerrariumSerial

# ---------------- FASTAPI APPLICATION ----------------

app = FastAPI(title="Terrarium Controller API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

terrarium = TerrariumSerial()


# ---------------- STARTUP / SHUTDOWN ----------------

@app.on_event("startup")
def startup_event():
    print("Starting Terrarium backend...")
    connected = terrarium.connect()
    print("ESP32 serial connected:", connected)
    if not connected:
        print("WARNING: ESP32 serial connection failed")


@app.on_event("shutdown")
def shutdown_event():
    terrarium.disconnect()


# ---------------- ROOT ----------------

@app.get("/")
def root():
    return {
        "application": "Terrarium Controller",
        "status": "running"
    }


# ---------------- STATUS ----------------
@app.get("/api/status")
def get_status():
    data = terrarium.get_data()

    rtc_data = data.get("time", {})

    return {
        "status": data["status"],
        "time": rtc_data,
        "rtc_time": rtc_data.get("rtc_time", "--:--:--")
    }
# ---------------- GET SETTINGS ----------------

@app.get("/api/settings")
def get_settings():
    data = terrarium.get_data()

    if not terrarium.settings_received:
        raise HTTPException(
            status_code=503,
            detail="Waiting for initial settings from ESP32"
        )

    return data["settings"]


# ---------------- PARTIAL SETTINGS MODEL ----------------

class SettingsModel(BaseModel):
    high_level: int | None = None
    low_level: int | None = None
    desired_ro: int | None = None

    on_hour: int | None = None
    on_minute: int | None = None
    off_hour: int | None = None
    off_minute: int | None = None

    time_relay: int | None = None

    mist_on_min: int | None = None
    mist_on_sec: int | None = None
    mist_off_min: int | None = None
    mist_off_sec: int | None = None
    mist_relay: int | None = None

    temp_high: int | None = None
    temp_low: int | None = None

    rain_on_min: int | None = None
    rain_on_sec: int | None = None
    rain_off_min: int | None = None
    rain_off_sec: int | None = None
    rain_relay: int | None = None


# ---------------- UPDATE SETTINGS ----------------

@app.post("/api/settings")
def update_settings(settings: SettingsModel):

    partial_values = settings.model_dump(
        exclude_unset=True,
        exclude_none=True
    )

    if not partial_values:
        raise HTTPException(
            status_code=400,
            detail="No settings were provided"
        )

    if not terrarium.settings_received:
        raise HTTPException(
            status_code=503,
            detail="ESP32 settings are not yet synchronized"
        )

    success = terrarium.update_settings(partial_values)

    if not success:
        raise HTTPException(
            status_code=500,
            detail="Failed to send settings to ESP32"
        )

    return {
        "message": "Settings transmitted to ESP32",
        "updated_fields": partial_values,
        "settings": terrarium.get_data()["settings"],
        "confirmation": "Pending ESP32 update"
    }


# ---------------- PAGE MODEL ----------------

class PageModel(BaseModel):
    page: str


# ---------------- CHANGE PAGE ----------------

@app.post("/api/page")
def change_page(page_data: PageModel):

    success = terrarium.send_title(page_data.page)

    if not success:
        raise HTTPException(
            status_code=400,
            detail="Invalid page or serial communication failure"
        )

    return {
        "message": "Page changed successfully",
        "page": page_data.page
    }
