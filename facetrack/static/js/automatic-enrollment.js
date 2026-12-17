const panel = document.querySelector("[data-auto-enrollment]");
const form = panel.querySelector("form");
const video = panel.querySelector("video");
const start = panel.querySelector("[data-start]");
const cancel = panel.querySelector("[data-cancel]");
const finish = panel.querySelector("[data-finish]");
const feedback = panel.querySelector("[data-feedback]");
const progress = panel.querySelector("progress");
const progressLabel = panel.querySelector("[data-progress-label]");
const fields = [...form.querySelectorAll("input:not([type=hidden])")];
const headers = {
  Accept: "application/json",
  "X-CSRFToken": form.elements.csrf_token.value,
};

let state = "IDLE";
let generation = 0;
let stream;
let endpoint;
let controller;
let accepted = 0;
const target = 20;
const NO_PROGRESS_MS = 25000;
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function update(next, message) {
  state = next;
  panel.dataset.state = next;
  const running = next === "CAPTURING" || next === "PROCESSING";
  const locked = running || next === "SUCCESS";
  fields.forEach((field) => { field.disabled = locked; });
  start.hidden = locked;
  start.disabled = locked;
  start.textContent = next === "ERROR" || next === "CANCELLED" ? "Thử lại" : "Bắt đầu đăng ký";
  cancel.hidden = !running;
  finish.hidden = next !== "SUCCESS";
  feedback.textContent = message;
  progress.value = accepted;
  progressLabel.textContent = "Tiến độ đăng ký: " + accepted + "/" + target + " ảnh";
}

function closeCamera() {
  stream?.getTracks().forEach((track) => track.stop());
  stream = undefined;
  video.srcObject = null;
}

async function request(url, method, body) {
  const active = new AbortController();
  controller = active;
  const timeout = setTimeout(() => active.abort(), 22000);
  try {
    const response = await fetch(url, { method, headers, body, signal: active.signal });
    return { status: response.status, data: await response.json().catch(() => ({})) };
  } finally {
    clearTimeout(timeout);
    if (controller === active) controller = undefined;
  }
}

function release(url) {
  if (!url) return Promise.resolve();
  return fetch(url + "/frame", {
    method: "DELETE", headers, keepalive: true, signal: AbortSignal.timeout(12000),
  }).then((response) => response.json()).catch(() => undefined);
}

function succeed(data) {
  if (data.saved !== true || data.accepted_count !== target) throw new Error("Máy chủ chưa xác nhận lưu đủ ảnh.");
  accepted = data.accepted_count;
  closeCamera();
  update("SUCCESS", "Đăng ký khuôn mặt thành công");
  finish.focus();
}

async function stop(next, message) {
  const attempt = ++generation;
  controller?.abort();
  closeCamera();
  const url = endpoint;
  endpoint = undefined;
  update("PROCESSING", "Đang đóng lượt đăng ký…");
  cancel.hidden = true;
  const outcome = await release(url);
  if (attempt !== generation) return;
  if (outcome?.saved === true && outcome.accepted_count === target) {
    succeed(outcome);
    return;
  }
  if (next === "CANCELLED") accepted = 0;
  if (url && !outcome) {
    message += " Chưa xác nhận được kết quả phía máy chủ. Kiểm tra danh sách sinh viên trước khi thử lại.";
  }
  update(next, message);
  start.focus();
}

function measure(name, start, end = performance.now()) {
  performance.measure("facetrack.enrollment." + name, { start, end });
}

function frame() {
  if (!video.videoWidth || video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) return null;
  const canvas = document.createElement("canvas");
  const scale = Math.min(1, 640 / video.videoWidth, 480 / video.videoHeight);
  canvas.width = Math.round(video.videoWidth * scale);
  canvas.height = Math.round(video.videoHeight * scale);
  canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
  return new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.82));
}

async function sendWithRetry(url, body, attempt) {
  for (let retry = 0; ; retry += 1) {
    if (attempt !== generation) return null;
    try {
      return await request(url, "POST", body);
    } catch (error) {
      if (attempt !== generation) return null;
      if (retry >= 2) throw new Error("Mất kết nối với máy chủ.");
      feedback.textContent = "Đang kết nối lại…";
      await sleep(1000 * (retry + 1));
    }
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!["IDLE", "ERROR", "CANCELLED"].includes(state)) return;
  const totalStart = performance.now();
  if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia || !crypto.randomUUID) {
    update("ERROR", "Camera cần HTTPS hoặc localhost và trình duyệt hỗ trợ.");
    return;
  }
  const attempt = ++generation;
  const body = new FormData(form);
  const url = panel.dataset.url.replace(/0{8}-0{4}-0{4}-0{4}-0{12}$/, crypto.randomUUID());
  accepted = 0;
  panel.dataset.captured = "0";
  panel.dataset.processed = "0";
  panel.dataset.rejected = "{}";
  update("CAPTURING", "Đang chờ cấp quyền camera…");
  let cameraDeadline;
  let producer;
  const pending = [];
  let inFlight = 0;
  let captured = 0;
  let maxAttempts = 60;
  let batchLimit = 4;
  let lastFrameTime = -1;
  let lastCaptureAt = -Infinity;
  let captureInterval = 250;
  let capturing = false;
  let captureError;
  let firstValidAt;
  let lastProgressAt;
  let lastHint;
  const serverTimings = { model_ms: 0, validation_ms: 0, embedding_ms: 0, save_ms: 0 };

  async function captureOne() {
    if (attempt !== generation || capturing || document.hidden ||
        captured >= maxAttempts || pending.length >= batchLimit ||
        (firstValidAt === undefined && pending.length + inFlight > 0) ||
        accepted + pending.length + inFlight >= target || video.currentTime === lastFrameTime) return;
    const at = performance.now();
    if (at - lastCaptureAt < captureInterval - 5) return;
    capturing = true;
    try {
      if (!video.videoWidth || video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) return;
      lastFrameTime = video.currentTime;
      lastCaptureAt = at;
      const image = await frame();
      if (attempt !== generation || !image) return;
      if (image.size > 1500000) throw new Error("Ảnh camera vượt giới hạn dung lượng.");
      pending.push({ image, at });
      captured += 1;
      panel.dataset.captured = String(captured);
    } catch (error) {
      captureError = error;
    } finally {
      capturing = false;
    }
  }

  try {
    cameraDeadline = setTimeout(() => {
      if (attempt === generation) void stop("ERROR", "Đã hết thời gian chờ quyền camera.");
    }, 30000);
    const camera = await navigator.mediaDevices.getUserMedia({
      audio: false, video: { facingMode: "user", width: { ideal: 640 }, height: { ideal: 480 } },
    });
    if (attempt !== generation) {
      camera.getTracks().forEach((track) => track.stop());
      return;
    }
    stream = camera;
    camera.getVideoTracks().forEach((track) => track.addEventListener("ended", () => {
      if (attempt === generation) void stop("ERROR", "Camera đã ngắt kết nối.");
    }));
    video.srcObject = stream;
    await video.play();
    clearTimeout(cameraDeadline);
    if (attempt !== generation) return;
    measure("camera", totalStart);
    endpoint = url;
    const initial = await sendWithRetry(url, body, attempt);
    if (attempt !== generation) return;
    if (initial.status !== 200) throw new Error(initial.data.error?.message ?? "Không thể bắt đầu đăng ký.");
    const interval = Math.min(1000, Math.max(250, initial.data.interval_ms || 250));
    captureInterval = interval;
    const deadline = performance.now() + 175000;
    maxAttempts = initial.data.max_attempts;
    batchLimit = initial.data.batch_limit;
    if (!Number.isInteger(maxAttempts) || maxAttempts < target ||
        !Number.isInteger(batchLimit) || batchLimit < 1 || batchLimit > 4) {
      throw new Error("Cấu hình thu ảnh từ máy chủ không hợp lệ.");
    }
    lastProgressAt = performance.now();
    producer = setInterval(() => { void captureOne(); }, interval);
    void captureOne();

    while (attempt === generation && performance.now() < deadline) {
      if (captureError) throw captureError;
      if (performance.now() - lastProgressAt >= NO_PROGRESS_MS ||
          (captured >= maxAttempts && !pending.length)) {
        throw new Error("Chưa thu đủ ảnh hợp lệ. " + (lastHint ?? "Hãy kiểm tra camera và ánh sáng."));
      }
      const capacity = firstValidAt === undefined ? 1 : Math.min(batchLimit, target - accepted);
      const batchSize = captured >= maxAttempts ? Math.min(capacity, pending.length) : capacity;
      if (pending.length < batchSize) {
        await sleep(25);
        continue;
      }

      const batch = pending.splice(0, batchSize);
      inFlight = batch.length;
      const payload = new FormData();
      for (const shot of batch) payload.append("images", shot.image, "frame.jpg");
      payload.append("sequence", accepted + 1);
      payload.append("batch_id", crypto.randomUUID());
      update("PROCESSING", lastHint ?? "Đang xác thực ảnh khuôn mặt…");
      let result;
      for (;;) {
        result = await sendWithRetry(url + "/frame", payload, attempt);
        if (attempt !== generation) return;
        if (!["AI_BUSY", "FRAME_BUSY"].includes(result.data.error?.code)) break;
        if (performance.now() >= deadline || performance.now() - lastProgressAt >= NO_PROGRESS_MS) {
          throw new Error("Máy chủ đang bận. Hãy thử lại.");
        }
        await sleep(interval);
      }
      inFlight = 0;
      const error = result.data.error;
      const count = result.data.accepted_count;
      if (result.status !== 200 || !Number.isInteger(count) || count < accepted || count > target) {
        throw new Error(error?.message ?? "Không thể xử lý lượt đăng ký.");
      }
      if (count > accepted) lastProgressAt = performance.now();
      accepted = count;
      lastHint = result.data.hint || undefined;
      panel.dataset.processed = String(result.data.processed_count);
      panel.dataset.rejected = JSON.stringify(result.data.rejected_counts ?? {});
      for (const key of Object.keys(serverTimings)) serverTimings[key] += result.data.timings?.[key] || 0;
      const approved = result.data.accepted_indexes ?? [];
      if (firstValidAt === undefined && approved.length) {
        firstValidAt = batch[approved[0]].at;
      }
      if (result.data.saved === true) {
        const lastAccepted = batch[approved.at(-1)]?.at;
        if (firstValidAt !== undefined && lastAccepted !== undefined) measure("capture", firstValidAt, lastAccepted);
        measure("total", totalStart);
        for (const [key, value] of Object.entries(serverTimings)) panel.dataset[key.replace("_ms", "Ms")] = String(value);
        succeed(result.data);
        return;
      }
      if (accepted === target) throw new Error("Máy chủ chưa xác nhận lưu hồ sơ.");
      update("CAPTURING", lastHint ?? "Tiếp tục nhìn thẳng vào camera.");
    }
    if (attempt === generation) throw new Error("Đã hết thời gian thu ảnh. " + (lastHint ?? "Hãy thử lại."));
  } catch (error) {
    if (attempt === generation) {
      await stop("ERROR", error.name === "NotAllowedError" ? "Bạn chưa cấp quyền camera." : error.message);
    }
  } finally {
    clearTimeout(cameraDeadline);
    clearInterval(producer);
    pending.length = 0;
  }
});

cancel.addEventListener("click", () => { void stop("CANCELLED", "Đã hủy đăng ký."); });
finish.addEventListener("click", () => {
  generation += 1;
  update("RESET", "");
  closeCamera();
  endpoint = undefined;
  form.reset();
  accepted = 0;
  update("IDLE", "Nhập thông tin để đăng ký sinh viên tiếp theo.");
  form.elements.code.focus();
});
window.addEventListener("pagehide", () => {
  generation += 1;
  controller?.abort();
  closeCamera();
  if (state !== "SUCCESS") void release(endpoint);
});
window.addEventListener("facetrack:session-ended", () => {
  if ((stream || endpoint || controller) && (state === "CAPTURING" || state === "PROCESSING")) void stop("ERROR", "Phiên đăng nhập đã kết thúc.");
});

update("IDLE", "Nhập thông tin để bắt đầu.");
