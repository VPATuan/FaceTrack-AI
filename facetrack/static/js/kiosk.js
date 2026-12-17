import { createAutomaticStation } from "./automatic-station.js";

const kiosk = document.querySelector("[data-kiosk]");
const classroom = kiosk.hasAttribute("data-classroom");
const zone = "Asia/Ho_Chi_Minh";
const clock = new Intl.DateTimeFormat("vi-VN", { timeZone: zone, timeStyle: "medium" });
const calendar = new Intl.DateTimeFormat("vi-VN", { timeZone: zone, dateStyle: "full" });
const tick = () => {
  const now = new Date();
  kiosk.querySelector("[data-clock]").textContent = clock.format(now);
  kiosk.querySelector("[data-date]").textContent = calendar.format(now);
};
tick();
setInterval(tick, 1000);

const fullscreen = kiosk.querySelector("[data-fullscreen]");
if (document.fullscreenEnabled) {
  fullscreen.hidden = false;
  fullscreen.addEventListener("click", async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await document.documentElement.requestFullscreen();
    } catch {
      fullscreen.textContent = "Toàn màn hình không khả dụng";
    }
  });
  document.addEventListener("fullscreenchange", () => {
    fullscreen.textContent = document.fullscreenElement ? "Thoát toàn màn hình" : "Toàn màn hình";
  });
}

const video = kiosk.querySelector("video");
if (video) {
  const start = kiosk.querySelector("[data-start]");
  const hint = kiosk.querySelector("[data-camera-hint]");
  const connection = kiosk.querySelector("[data-connection]");
  const buttons = [...kiosk.querySelectorAll("[data-action]")];
  const message = kiosk.querySelector("[data-message]");
  const person = kiosk.querySelector("[data-person]");
  const recorded = kiosk.querySelector("[data-recorded]");
  let stream;
  let busy = false;
  let connected = false;
  let cameraGeneration = 0;
  let resultTimer;
  let sessionTimer;
  let polling = false;
  let closed = false;
  const pending = new Map();

  function ready() {
    return Boolean(connected && !closed && !document.hidden && stream && video.readyState >= 2);
  }

  function controls() {
    for (const button of buttons) button.disabled = busy || !ready() || Boolean(automatic?.enabled());
  }

  function show(text, tone = "") {
    clearTimeout(resultTimer);
    message.parentElement.dataset.tone = tone;
    message.textContent = text;
    person.textContent = "";
    recorded.textContent = "";
    recorded.removeAttribute("datetime");
  }

  function showResult(data, text = data.message) {
    show(text, "success");
    person.textContent = classroom ? data.name + " · " + data.code : data.name + " · " + data.employee_code;
    recorded.dateTime = classroom ? data.stamp : data.recorded_at_utc;
    recorded.textContent = clock.format(new Date(recorded.dateTime));
  }

  async function capture(width, height) {
    const canvas = document.createElement("canvas");
    const scale = Math.min(1, width / video.videoWidth, height / video.videoHeight);
    canvas.width = Math.round(video.videoWidth * scale);
    canvas.height = Math.round(video.videoHeight * scale);
    canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
    return new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.85));
  }

  const automatic = kiosk.dataset.autoUrl ? createAutomaticStation({
    root: kiosk, toggle: kiosk.querySelector("[data-auto-toggle]"), ready, controls, show,
    result: showResult, frame: capture, refresh: () => { void poll(); }, required: 3,
    take() {
      if (busy) return false;
      busy = true;
      controls();
      return true;
    },
    release() {
      busy = false;
      controls();
    },
    close(login) {
      closeSession();
      if (login) window.location.assign(kiosk.dataset.loginUrl);
    },
  }) : null;

  function closeSession() {
    closed = true;
    connected = false;
    clearTimeout(sessionTimer);
    stop("Camera đã dừng.");
    start.disabled = true;
    if (automatic) automatic.display("SESSION_CLOSED", "Buổi điểm danh đã đóng hoặc phiên không còn hiệu lực.");
    else show("Buổi điểm danh đã đóng hoặc phiên không còn hiệu lực.");
  }

  function stop(text = "Camera đã dừng.") {
    automatic?.cancel();
    cameraGeneration += 1;
    stream?.getTracks().forEach((track) => track.stop());
    stream = undefined;
    video.srcObject = null;
    hint.textContent = typeof text === "string" ? text : "Camera đã dừng.";
    start.disabled = closed;
    controls();
  }

  function listPeople(people) {
    const list = kiosk.querySelector("[data-people]");
    list.replaceChildren();
    for (const entry of people) {
      const row = document.createElement("li");
      row.textContent = `${entry.code} · ${entry.name} · ${clock.format(new Date(entry.stamp))}`;
      list.append(row);
    }
    if (!people.length) {
      const empty = document.createElement("li");
      empty.textContent = "Chưa có lượt điểm danh.";
      list.append(empty);
    }
  }

  async function poll() {
    if (polling || closed) return;
    polling = true;
    const started = performance.now();
    try {
      const response = await fetch(kiosk.dataset.statusUrl, {
        cache: "no-store", signal: AbortSignal.timeout(4000),
      });
      const data = response.ok ? await response.json() : {};
      if (data.csrf) kiosk.dataset.csrf = data.csrf;
      connected = response.ok;
      connection.textContent = response.ok ? "Đã kết nối" : "Thiết bị chưa được cấp quyền";
      if (classroom && response.ok) {
        connected = data.open;
        connection.textContent = connected ? "Buổi điểm danh đang mở" : "Buổi điểm danh đã kết thúc";
        kiosk.querySelector('input[name="csrf_token"]').value = data.csrf;
        listPeople(data.people);
        if (!data.open) {
          closeSession();
          return;
        }
        if (Number.isFinite(data.remaining_ms)) {
          clearTimeout(sessionTimer);
          sessionTimer = setTimeout(closeSession, Math.max(0, data.remaining_ms - (performance.now() - started)));
        }
      }
      if (classroom && response.status === 403) closeSession();
      if (response.status === 401) {
        if (classroom) closeSession();
        else stop();
        if (classroom) window.location.assign(kiosk.dataset.loginUrl);
        else window.location.reload();
      }
    } catch {
      connected = false;
      connection.textContent = "Mất kết nối";
      automatic?.cancel();
      automatic?.display("CONNECTION_ERROR", "Mất kết nối. Đang chờ kết nối lại.", "error");
    } finally {
      polling = false;
      controls();
      automatic?.resume();
    }
  }

  start.addEventListener("click", async () => {
    if (closed) return;
    start.disabled = true;
    automatic?.armAudio();
    if (!navigator.mediaDevices?.getUserMedia) {
      hint.textContent = "Camera cần HTTPS hoặc localhost và trình duyệt tương thích.";
      start.disabled = false;
      return;
    }
    const generation = ++cameraGeneration;
    try {
      const acquired = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "user", width: { ideal: 640 }, height: { ideal: 480 },
                 ...(classroom ? { frameRate: { ideal: Number(kiosk.dataset.previewFps) || 30, max: Number(kiosk.dataset.previewFps) || 30 } } : {}) },
        audio: false,
      });
      if (generation !== cameraGeneration) {
        acquired.getTracks().forEach((track) => track.stop());
        return;
      }
      stream = acquired;
      video.srcObject = stream;
      stream.getVideoTracks()[0].addEventListener("ended", () => {
        if (generation !== cameraGeneration) return;
        stop("Camera đã ngắt kết nối.");
        automatic?.display("WAITING", "Mở lại camera để tiếp tục.", "error");
      });
      await video.play();
      if (generation !== cameraGeneration) return;
      hint.textContent = "Camera đang hoạt động. Hãy nhìn thẳng và đặt khuôn mặt trong khung.";
      automatic?.resume();
    } catch {
      if (generation !== cameraGeneration) return;
      stop();
      hint.textContent = "Không mở được camera. Kiểm tra thiết bị và quyền truy cập.";
    }
    controls();
  });

  for (const button of buttons) button.addEventListener("click", async () => {
    if (busy || !ready() || automatic?.enabled()) return;
    busy = true;
    controls();
    show("Đang nhận diện…");
    try {
      const blob = await capture(960, 960);
      if (!blob) throw new Error();
      const body = new FormData();
      body.append("image", blob, "frame.jpg");
      const key = pending.get(button) ?? crypto.randomUUID();
      pending.set(button, key);
      const response = await fetch(button.dataset.action, {
        method: "POST", body,
        headers: { "X-CSRFToken": kiosk.dataset.csrf, "Idempotency-Key": key, Accept: "application/json" },
        signal: AbortSignal.timeout(35000),
      });
      if (response.status < 500) pending.delete(button);
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        show(data.error?.message ?? "Không thể ghi chấm công. Hãy tải lại trang nếu lỗi tiếp diễn.", "error");
        if (classroom && data.error?.code === "STATION_CLOSED") closeSession();
        if (response.status === 401) await poll();
        return;
      }
      if (closed) return;
      showResult(data);
      resultTimer = setTimeout(() => show("Sẵn sàng nhận diện"), 8000);
      if (classroom) await poll();
    } catch {
      show("Không nhận được phản hồi. Thử lại để kiểm tra trạng thái chấm công.", "error");
    } finally {
      busy = false;
      controls();
    }
  });

  window.addEventListener("pagehide", stop);
  const onVideoReady = () => { controls(); automatic?.resume(); };
  video.addEventListener("loadeddata", onVideoReady);
  video.addEventListener("playing", onVideoReady);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) automatic?.cancel();
    else if (classroom) void poll();
    controls();
  });
  window.addEventListener("online", poll);
  window.addEventListener("offline", () => {
    connected = false;
    automatic?.cancel();
    automatic?.display("CONNECTION_ERROR", "Mất kết nối mạng.", "error");
    controls();
    void poll();
  });
  setInterval(poll, 10000);
  poll();
}
