
// ==========================================
// TERRARIUM UI + FASTAPI + ESP32 INTEGRATION
// ==========================================

const API_BASE = "http://192.168.0.66:8000";

const pages = [...document.querySelectorAll(".page")];
const navButtons = [...document.querySelectorAll(".nav-button")];

let currentPage = 0;
let toastTimeout;
let apiConnected = false;

let settingsDirty = false;
const dirtyFields = new Set();


// ==========================================
// SETTINGS FIELD ORDER
// ==========================================

const settingFields = [
    "high_level",
    "low_level",
    "desired_ro",
    "on_hour",
    "on_minute",
    "off_hour",
    "off_minute",
    "mist_on_min",
    "mist_on_sec",
    "mist_off_min",
    "mist_off_sec",
    "rain_on_min",
    "rain_on_sec",
    "rain_off_min",
    "rain_off_sec",
    "temp_high",
    "temp_low"
];


// ==========================================
// PAGE NAVIGATION
// ==========================================

function showPage(index) {

    if (index < 0 || index >= pages.length) return;

    pages[currentPage].classList.remove("active");
    navButtons[currentPage].classList.remove("active");

    currentPage = index;

    pages[currentPage].classList.add("active");
    navButtons[currentPage].classList.add("active");

    history.replaceState(null, "", `#${pages[currentPage].id}`);
}

document.querySelectorAll("[data-go]").forEach(button => {

    button.addEventListener("click", () => {
        showPage(Number(button.dataset.go));
    });

});


// ==========================================
// STEPPER CONTROLS
// ==========================================

const steppers = [...document.querySelectorAll(".stepper")];

steppers.forEach((stepper, index) => {

    const output = stepper.querySelector("output");

    const min = Number(stepper.dataset.min ?? 0);
    const max = Number(stepper.dataset.max ?? 100);
    const pad = Number(stepper.dataset.pad ?? 0);

    let value = Number(
        stepper.dataset.initial ?? output.textContent.trim()
    );

    function render() {
        output.textContent = String(value).padStart(pad, "0");
    }

    // Manual Web UI changes

    stepper.querySelectorAll("button[data-step]").forEach(button => {

        button.addEventListener("click", () => {

            value = Math.max(
                min,
                Math.min(max, value + Number(button.dataset.step))
            );

            const field = settingFields[index];

            if (field) {
                dirtyFields.add(field);
            }

            settingsDirty = dirtyFields.size > 0;

            render();

        });

    });

    // Read current value

    stepper.getValue = () => value;

    // Update value received from API
    // Do not mark API updates as dirty

    stepper.setValue = newValue => {

        value = Math.max(
            min,
            Math.min(max, Number(newValue) || 0)
        );

        render();

    };

    render();

});


// ==========================================
// ESP32 RTC CLOCK
// ==========================================

function updateRTCClock(rtcTime) {

    const headerClock = document.getElementById("headerClock");
    const largeClock = document.getElementById("largeClock");

    const displayTime = rtcTime || "--:--:--";

    if (headerClock) {
        headerClock.textContent = displayTime;
    }

    if (largeClock) {
        largeClock.textContent = displayTime;
    }

}


// ==========================================
// TOAST MESSAGE
// ==========================================

function showToast(message) {

    const toast = document.getElementById("toast");

    if (!toast) return;

    toast.textContent = message;
    toast.classList.add("show");

    clearTimeout(toastTimeout);

    toastTimeout = setTimeout(() => {
        toast.classList.remove("show");
    }, 2500);

}


// ==========================================
// API CONNECTION INDICATOR
// ==========================================

function setConnectionStatus(connected) {

    apiConnected = connected;

    const indicator = document.querySelector(".live-indicator");

    if (!indicator) return;

    indicator.style.background =
        connected ? "#00a96b" : "#e54848";

    indicator.style.boxShadow = connected
        ? "0 0 12px #00c982"
        : "0 0 12px #e54848";

    indicator.title = connected
        ? "API Connected"
        : "API Disconnected";

}


// ==========================================
// LIVE TANK STATUS
// ==========================================

function updateTank(valueId, value, meterIndex) {

    const valueElement = document.getElementById(valueId);

    if (!valueElement) return;

    valueElement.textContent = value ?? 0;

    const tankCards = document.querySelectorAll(".tank-card");
    const card = tankCards[meterIndex];

    if (card) {

        const meter = card.querySelector(".meter span");

        if (meter) {

            const percentage = Math.max(
                0,
                Math.min(100, (Number(value) / 50) * 100)
            );

            meter.style.width = percentage + "%";

        }

    }

}


// ==========================================
// PUMP STATUS
// ==========================================

function updatePumpStatus(value) {

    const pump = document.getElementById("pumpStatus");

    if (!pump) return;

    const isOn = Number(value) === 1;

    pump.textContent = isOn
        ? "● PUMP: ON"
        : "● PUMP: OFF";

    pump.classList.remove("status-on", "status-off");

    pump.classList.add(
        isOn ? "status-on" : "status-off"
    );

}


// ==========================================
// RELAY STATUS
// ==========================================

function updateRelay(id, value) {

    const element = document.getElementById(id);

    if (!element) return;

    if (Number(value) === 1 && value !== null) {

        element.textContent = "● ON";
        element.className = "status-pill status-on";

    } else if (Number(value) === 0 && value !== null) {

        element.textContent = "● OFF";
        element.className = "status-pill status-off";

    } else {

        element.textContent = "● UNKNOWN";
        element.className = "status-pill status-off";

    }

}


// ==========================================
// TEMPERATURE STATUS
// ==========================================

function updateTemperature(value) {

    const temperatureValue =
        document.getElementById("temperatureValue");

    const message =
        document.getElementById("sensorMessage");

    const sensorLine =
        document.getElementById("sensorConnection");

    if (
        value === null ||
        value === undefined ||
        !Number.isFinite(Number(value)) ||
        Number(value) === 129
    ) {

        if (temperatureValue) {
            temperatureValue.textContent = "--";
        }

        if (message) {
            message.textContent = "Temperature sensor error";
        }

        if (sensorLine) {
            sensorLine.innerHTML =
                '<span style="background:#e54848"></span> SENSOR ERROR';
        }

        return;

    }

    if (temperatureValue) {
        temperatureValue.textContent = Number(value);
    }

    if (message) {
        message.textContent = "Live sensor reading";
    }

    if (sensorLine) {
        sensorLine.innerHTML =
            '<span style="background:#00a96b"></span> SENSOR CONNECTED';
    }

}


// ==========================================
// LOAD LIVE STATUS
// ==========================================


async function loadStatus() {
    try {
        const response = await fetch(
            `${API_BASE}/api/status?t=${Date.now()}`,
            { cache: "no-store" }
        );

        if (!response.ok) {
            throw new Error(`Status API error: ${response.status}`);
        }

        const data = await response.json();
        const status = data.status || {};

        // Update ESP32 RTC time
        updateRTCClock(
            data.rtc_time || data.time?.rtc_time || "--:--:--"
        );

        // Update tank levels
        updateTank("roValue", status.ro, 0);
        updateTank("drainValue", status.drain, 1);
        updateTank("chlorineValue", status.chlorine, 2);

        // Update pump
        updatePumpStatus(status.pump);

        // Update relay statuses
        //updateRelay("timePageStatus", status.time_relay);
        updateRelay("mistPageStatus", status.mist_relay);
        updateRelay("rainPageStatus", status.rain_relay);

        // Update temperature
        updateTemperature(status.temperature);

        setConnectionStatus(true);

        console.log("Live status:", status);
        console.log("ESP32 RTC:", data.rtc_time);

    } catch (error) {
        console.error("Status update error:", error);
        setConnectionStatus(false);

        updateRelay("mistPageStatus", null);
        updateRelay("timePageStatus", null);
        updateRelay("rainPageStatus", null);
    }
}

// Refresh every 2 seconds
loadStatus();
setInterval(loadStatus, 2000);
// ==========================================
// DEFAULT SETTINGS
// ==========================================

let savedSettings = {

    high_level: 0,
    low_level: 0,
    desired_ro: 0,

    on_hour: 0,
    on_minute: 0,
    off_hour: 0,
    off_minute: 0,

    time_relay: 0,

    mist_on_min: 0,
    mist_on_sec: 0,
    mist_off_min: 0,
    mist_off_sec: 0,
    mist_relay: 0,

    temp_high: 27,
    temp_low: 22,

    rain_on_min: 0,
    rain_on_sec: 0,
    rain_off_min: 0,
    rain_off_sec: 0,
    rain_relay: 0

};


// ==========================================
// SETTINGS GROUPS
// ==========================================

const settingsGroups = {

    "Tank settings": [
        "high_level",
        "low_level",
        "desired_ro"
    ],

    "Time settings": [
        "on_hour",
        "on_minute",
        "off_hour",
        "off_minute"
    ],

    "Mist settings": [
        "mist_on_min",
        "mist_on_sec",
        "mist_off_min",
        "mist_off_sec"
    ],

    "Rain settings": [
        "rain_on_min",
        "rain_on_sec",
        "rain_off_min",
        "rain_off_sec"
    ],

    "Temperature settings": [
        "temp_high",
        "temp_low"
    ]

};


// ==========================================
// LOAD SETTINGS FROM FASTAPI
// ==========================================

let settingsPolling = false;

async function loadSettings(force = false) {

    // Prevent overlapping requests

    if (settingsPolling) return;

    settingsPolling = true;

    try {

        const response = await fetch(
            `${API_BASE}/api/settings?t=${Date.now()}`,
            { cache: "no-store" }
        );

        if (!response.ok) {
            throw new Error("Settings API error");
        }

        const data = await response.json();

        console.log("Settings received:", data);
        // Read ESP32 schedule state
        updateRelay("timePageStatus", data.time_relay);

        savedSettings = {
            ...savedSettings,
            ...data
        };

        settingFields.forEach((field, index) => {

            // Protect only unsaved Web UI fields

            if (dirtyFields.has(field) && !force) {
                return;
            }

            if (data[field] !== undefined) {

                steppers[index].setValue(data[field]);

            }

        });

    } catch (error) {

        console.error("Settings loading error:", error);

    } finally {

        settingsPolling = false;

    }

}


// Initial settings load

loadSettings();


// Continuous Phone UI -> Web UI synchronization

setInterval(() => {

    loadSettings();

}, 2000);


// ==========================================
// COLLECT SELECTED SETTINGS
// ==========================================

function collectSettings(fields) {

    const settings = {};

    fields.forEach(field => {

        const index = settingFields.indexOf(field);

        if (index !== -1) {

            settings[field] = steppers[index].getValue();

        }

    });

    return settings;

}


// ==========================================
// SAVE SETTINGS TO FASTAPI
// ==========================================

async function saveSettings(saveType) {

    const fields = settingsGroups[saveType];

    if (!fields) {

        showToast("Invalid settings section");
        return false;

    }

    const settings = collectSettings(fields);

    try {

        const response = await fetch(
            `${API_BASE}/api/settings`,
            {

                method: "POST",

                headers: {
                    "Content-Type": "application/json"
                },

                body: JSON.stringify(settings)

            }
        );

        if (!response.ok) {
            throw new Error("Settings save failed");
        }

        const result = await response.json();

        savedSettings = {
            ...savedSettings,
            ...result.settings
        };

        // Clear only the fields saved in this section

        fields.forEach(field => {
            dirtyFields.delete(field);
        });

        settingsDirty = dirtyFields.size > 0;

        // Load the latest settings from FastAPI

        await loadSettings(true);

        showToast(`${saveType} saved successfully`);

        console.log("Updated settings:", result.settings);

        return true;

    } catch (error) {

        console.error("Save settings error:", error);

        showToast(`${saveType} save failed`);

        return false;

    }

}


// ==========================================
// SAVE BUTTONS
// ==========================================

document.querySelectorAll("[data-save]").forEach(button => {

    button.addEventListener("click", async () => {

        const saveType = button.dataset.save;

        button.disabled = true;

        const originalText = button.textContent;

        button.textContent = "SAVING...";

        try {

            const success = await saveSettings(saveType);

            if (success && saveType === "Time settings") {

                showToast(
                    "Light ON/OFF schedule saved successfully"
                );

            }

        } finally {

            button.disabled = false;

            button.textContent = originalText;

        }

    });

});


// ==========================================
// KEYBOARD NAVIGATION
// ==========================================

document.addEventListener("keydown", event => {

    if (event.key === "ArrowRight") {
        showPage(currentPage + 1);
    }

    if (event.key === "ArrowLeft") {
        showPage(currentPage - 1);
    }

});


// ==========================================
// SWIPE NAVIGATION
// ==========================================

const swipeArea = document.querySelector(".main-content");

let swipeStartX = 0;
let swipeStartY = 0;
let pointerDown = false;

if (swipeArea) {

    swipeArea.addEventListener("pointerdown", event => {

        if (
            event.target.closest(
                "button, input, select, textarea, a, .stepper"
            )
        ) {
            return;
        }

        pointerDown = true;

        swipeStartX = event.clientX;
        swipeStartY = event.clientY;

    });

    swipeArea.addEventListener("pointerup", event => {

        if (!pointerDown) return;

        pointerDown = false;

        const dx = event.clientX - swipeStartX;
        const dy = event.clientY - swipeStartY;

        if (
            Math.abs(dx) > 65 &&
            Math.abs(dx) > Math.abs(dy) * 1.2
        ) {

            showPage(
                currentPage + (dx < 0 ? 1 : -1)
            );

        }

    });

    swipeArea.addEventListener("pointercancel", () => {
        pointerDown = false;
    });

}


// ==========================================
// OPEN PAGE FROM URL HASH
// ==========================================

const initialId = location.hash.slice(1);

const initialIndex = pages.findIndex(
    page => page.id === initialId
);

if (initialIndex > 0) {
    showPage(initialIndex);
}
