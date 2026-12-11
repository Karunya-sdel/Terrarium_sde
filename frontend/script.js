const API = "http://127.0.0.1:8000";

async function updateDashboard() {
    try {
        const response = await fetch(`${API}/api/status`);

        if (!response.ok) {
            throw new Error("API error");
        }

        const data = await response.json();

        const s = data.status;
        const t = data.time;

        // Tank readings
        document.getElementById("ro").textContent = s.ro;
        document.getElementById("drain").textContent = s.drain;
        document.getElementById("chlorine").textContent = s.chlorine;
        document.getElementById("temperature").textContent = s.temperature;

        // Relay statuses
        updateRelay("pump", s.pump);
        updateRelay("time_relay", s.time_relay);
        updateRelay("mist_relay", s.mist_relay);
        updateRelay("rain_relay", s.rain_relay);

        // Controller time
        const controllerTime = formatTime(t.hour, t.minute, t.second);

        document.getElementById("controllerTime").textContent = controllerTime;
        document.getElementById("timeDisplay").textContent = controllerTime;

        document.getElementById("tempPage").textContent = s.temperature;
        document.getElementById("mistPageStatus").textContent =
            s.mist_relay ? "ON" : "OFF";

        document.getElementById("rainPageStatus").textContent =
            s.rain_relay ? "ON" : "OFF";

        // Tank details page
        updateTankDetails(s);

        // Connection indicator
        const statusElement = document.getElementById("connectionStatus");
        statusElement.textContent = "● Connected to ESP32";
        statusElement.style.color = "#4ade80";

    } catch (error) {
        const statusElement = document.getElementById("connectionStatus");
        statusElement.textContent = "● Connection Lost";
        statusElement.style.color = "#f87171";

        console.error("Dashboard update error:", error);
    }
}


function updateRelay(id, value) {
    const element = document.getElementById(id);

    if (value === 1) {
        element.textContent = "ON";
        element.className = "status on";
    } else {
        element.textContent = "OFF";
        element.className = "status off";
    }
}


function formatTime(hour, minute, second) {
    return String(hour).padStart(2, "0") + ":" +
           String(minute).padStart(2, "0") + ":" +
           String(second).padStart(2, "0");
}


function updateTankDetails(s) {
    const tankDetails = document.getElementById("tankDetails");

    tankDetails.innerHTML = `
        <div class="card">
            <h3>RO Tank</h3>
            <div class="value">${s.ro}%</div>
        </div>

        <div class="card">
            <h3>Drain Tank</h3>
            <div class="value">${s.drain}%</div>
        </div>

        <div class="card">
            <h3>Chlorine Tank</h3>
            <div class="value">${s.chlorine}%</div>
        </div>
    `;
}


function showPage(pageName) {
    document.querySelectorAll(".page").forEach(page => {
        page.classList.remove("active");
    });

    const selectedPage = document.getElementById(pageName);

    if (selectedPage) {
        selectedPage.classList.add("active");
    }
}


async function setControllerTime() {
    const now = new Date();

    const timeData = {
        hour: now.getHours(),
        minute: now.getMinutes(),
        second: now.getSeconds()
    };

    try {
        const response = await fetch(`${API}/api/time`, {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify(timeData)
        });

        const result = await response.json();

        if (response.ok) {
            alert("Time sent to controller successfully!");
        } else {
            alert("Failed to set controller time: " + result.detail);
        }

    } catch (error) {
        alert("Unable to connect to backend.");
        console.error(error);
    }
}


// Initial update
updateDashboard();

// Refresh every second
setInterval(updateDashboard, 1000);
