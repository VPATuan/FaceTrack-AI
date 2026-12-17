const clock = document.querySelector("[data-clock]");
if (clock) {
  const formatter = new Intl.DateTimeFormat("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh",
    hourCycle: "h23",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
  const updateClock = () => { clock.textContent = formatter.format(new Date()); };
  updateClock();
  setInterval(updateClock, 1000);
}

const cameraPanel = document.querySelector("[data-face-camera]");
if (cameraPanel) setupCamera(cameraPanel);

function setupCamera(panel) {
  const select = (name) => panel.querySelector(`[data-${name}]`);
  const video = panel.querySelector("video");
  const start = select("camera-start");
  const stop = select("camera-stop");
  const placeholder = select("camera-placeholder");
  const cameraMessage = select("camera-message");
  const capture = select("face-capture");
  const submit = select("face-submit");
  const clear = select("face-clear");
  const revoke = select("face-revoke");
  const result = select("face-message");
  const status = select("face-status");
  const score = select("face-score");
  const progress = select("sample-progress");
  const enrollment = panel.dataset.mode === "enroll";
  const actions = [...panel.querySelectorAll("[data-attendance-action]")];
  const pending = new Map();
  const enrolled = panel.dataset.enrolled === "true";
  const requiredSamples = Number(panel.dataset.sampleCount);
  const samples = [];
  let stream;
  let opening = false;
  let ready = false;
  let busy = false;
  let generation = 0;
  let requestController;
  let hasProfile = revoke && !revoke.disabled;
  let today = panel.dataset.summary ? JSON.parse(panel.dataset.summary) : null;
  const confirmAction = (message, settings) => window.FaceTrackUI?.confirm(message, settings) ?? Promise.resolve(window.confirm(message));

  function cameraFeedback(message, tone = "info") {
    cameraMessage.textContent = message;
    cameraMessage.dataset.tone = tone;
  }

  function showResult(message, tone) {
    result.textContent = message;
    result.dataset.tone = tone;
    window.FaceTrackUI?.notify(message, tone, { announce: false });
  }

  function faceStatus(message, tone = "info") {
    status.textContent = message;
    status.classList.remove("tone-muted", "tone-open", "tone-full", "tone-absent");
    status.classList.add({ info: "tone-open", success: "tone-full", danger: "tone-absent" }[tone]);
  }

  function refresh() {
    start.disabled = opening || Boolean(stream);
    stop.disabled = !(opening || stream);
    placeholder.hidden = ready;
    if (submit) submit.disabled = busy || samples.length !== requiredSamples;
    for (const button of actions) {
      const action = button.dataset.attendanceAction;
      const allowed = action === "check-in" ? today.can_check_in : today.can_check_out;
      button.disabled = busy || !enrolled || !ready || (!allowed && !pending.has(action));
    }
    if (capture) capture.disabled = busy || !ready || samples.length >= requiredSamples;
    if (clear) clear.disabled = busy || samples.length === 0;
    if (revoke) revoke.disabled = busy || !hasProfile;
    if (progress) progress.textContent = `${samples.length} / ${requiredSamples} ảnh`;
  }

  function stopCamera() {
    generation += 1;
    opening = false;
    ready = false;
    stream?.getTracks().forEach((track) => track.stop());
    stream = undefined;
    video.srcObject = null;
    start.classList.remove("is-loading");
    start.removeAttribute("aria-busy");
    cameraFeedback("");
    refresh();
  }

  start.addEventListener("click", async () => {
    if (opening) return;
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
      cameraFeedback("Camera cần HTTPS hoặc trang localhost và trình duyệt hỗ trợ.", "warning");
      return;
    }

    const attempt = ++generation;
    opening = true;
    cameraFeedback("Đang chờ quyền truy cập camera…");
    start.classList.add("is-loading");
    start.setAttribute("aria-busy", "true");
    refresh();
    try {
      const acquired = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: { facingMode: "user", width: { ideal: 1280 }, height: { ideal: 720 } },
      });
      if (attempt !== generation) {
        acquired.getTracks().forEach((track) => track.stop());
        return;
      }
      stream = acquired;
      stream.getVideoTracks().forEach((track) => {
        track.addEventListener("ended", () => {
          if (attempt === generation) {
            stopCamera();
            cameraFeedback("Camera đã bị ngắt kết nối.", "warning");
          }
        });
      });
      video.srcObject = stream;
      await video.play();
      if (attempt === generation) {
        ready = video.videoWidth > 0;
        cameraFeedback(ready ? "Camera đang hoạt động." : "Chưa nhận được hình ảnh từ camera.", ready ? "success" : "warning");
      }
    } catch (error) {
      if (attempt !== generation) return;
      stopCamera();
      const messages = {
        NotAllowedError: "Bạn chưa cấp quyền camera. Hãy kiểm tra quyền của trang trong trình duyệt.",
        NotFoundError: "Không tìm thấy camera trên thiết bị.",
        NotReadableError: "Không thể mở camera. Hãy kiểm tra camera có đang được ứng dụng khác sử dụng.",
        OverconstrainedError: "Camera không hỗ trợ cấu hình video được yêu cầu.",
      };
      cameraFeedback(messages[error.name] ?? "Không thể mở camera.", "danger");
    } finally {
      if (attempt === generation) {
        opening = false;
        start.classList.remove("is-loading");
        start.removeAttribute("aria-busy");
      }
      refresh();
    }
  });

  stop.addEventListener("click", () => {
    stopCamera();
    start.focus();
  });
  window.addEventListener("pagehide", () => {
    requestController?.abort();
    samples.length = 0;
    stopCamera();
  });
  window.addEventListener("facetrack:session-ended", stopCamera);

  async function captureFrame() {
    if (!ready || !video.videoWidth || video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) {
      throw new Error("Camera chưa có khung hình. Hãy thử lại sau.");
    }
    const canvas = document.createElement("canvas");
    const scale = Math.min(1, 1280 / Math.max(video.videoWidth, video.videoHeight));
    canvas.width = Math.round(video.videoWidth * scale);
    canvas.height = Math.round(video.videoHeight * scale);
    canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
    const image = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.88));
    if (!image) throw new Error("Không thể chụp khung hình.");
    return image;
  }

  async function send(method, body, url = panel.dataset.url, requestKey) {
    requestController = new AbortController();
    const timeout = setTimeout(() => requestController?.abort(), 45000);
    try {
      const headers = { "X-CSRFToken": panel.dataset.csrf, Accept: "application/json" };
      if (requestKey) headers["Idempotency-Key"] = requestKey;
      const response = await fetch(url, {
        method, body, signal: requestController.signal,
        headers,
      });
      const data = await response.json().catch(() => ({}));
      if (response.status === 401) {
        stopCamera();
        const urls = document.body.dataset;
        location.replace(data.error?.code === "SESSION_REPLACED" ? urls.replacedUrl : urls.loginUrl);
      }
      return { data, response };
    } finally {
      clearTimeout(timeout);
      requestController = undefined;
    }
  }

  async function process(button, operation) {
    if (busy) return;
    busy = true;
    result.textContent = "";
    button.classList.add("is-loading");
    button.setAttribute("aria-busy", "true");
    refresh();
    try {
      await operation();
    } catch (error) {
      const message = error.name === "AbortError" ? "Yêu cầu đã hết thời gian chờ."
        : error instanceof TypeError ? "Không kết nối được máy chủ. Hãy thử lại." : error.message;
      showResult(message, "danger");
      if (!enrollment) faceStatus("Không thể xác minh", "danger");
    } finally {
      busy = false;
      button.classList.remove("is-loading");
      button.removeAttribute("aria-busy");
      refresh();
    }
  }

  capture?.addEventListener("click", () => process(capture, async () => {
    samples.push(await captureFrame());
  }));

  clear?.addEventListener("click", () => {
    samples.length = 0;
    result.textContent = "";
    refresh();
  });

  submit?.addEventListener("click", async () => {
    if (hasProfile && !await confirmAction("Thay thế mẫu khuôn mặt đang dùng của nhân viên này?")) return;
    await process(submit, async () => {
      const body = new FormData();
      samples.forEach((sample, i) => body.append("images", sample, `sample-${i + 1}.jpg`));
      if (panel.querySelector("[data-kiosk-consent]")?.checked) body.append("kiosk_consent", "yes");
      const { data, response } = await send("POST", body);
      if (response.ok) {
        samples.length = 0;
        hasProfile = true;
        faceStatus("Đã có mẫu khuôn mặt", "success");
        showResult(`Đã lưu mẫu từ ${data.samples} ảnh.`, "success");
        return;
      }
      showResult(data.message ?? data.error?.message ?? "Không thể xử lý ảnh. Hãy thử lại.", "danger");
    });
  });

  function renderToday(summary) {
    today = summary;
    const time = new Intl.DateTimeFormat("vi-VN", {
      timeZone: "Asia/Ho_Chi_Minh", hour: "2-digit", minute: "2-digit", second: "2-digit",
    });
    const todayStatus = select("attendance-status");
    const flags = summary.flags;
    const tone = ["absent", "missing_check_out", "late", "early_leave", "full_day", "present", "pending"]
      .find((flag) => flags.includes(flag));
    const tones = { absent: "absent", missing_check_out: "missing", late: "exception", early_leave: "exception",
      full_day: "full", present: "open", pending: "open" };
    todayStatus.className = `status-pill tone-${tones[tone] ?? "muted"}`;
    todayStatus.textContent = summary.labels.join(" · ");
    select("check-in-time").textContent = summary.check_in_utc ? time.format(new Date(summary.check_in_utc)) : "—";
    select("check-out-time").textContent = summary.check_out_utc ? time.format(new Date(summary.check_out_utc)) : "—";
    select("worked-time").textContent = summary.worked_minutes === null ? "—" : `${summary.worked_minutes} phút`;
    select("attendance-deviation").textContent = summary.check_in_utc
      ? `${summary.late_minutes} phút / ${summary.check_out_utc ? `${summary.early_minutes} phút` : "—"}` : "—";
    refresh();
  }

  async function updateToday(duringSubmission = false) {
    try {
      const response = await fetch(panel.dataset.todayUrl, { cache: "no-store", signal: AbortSignal.timeout(4000) });
      if (response.ok && (!busy || duringSubmission)) renderToday(await response.json());
    } catch {
      // The next refresh can recover after a network interruption.
    }
  }

  for (const button of actions) {
    button.addEventListener("click", () => process(button, async () => {
      const action = button.dataset.attendanceAction;
      score.textContent = "—";
      faceStatus("Đang xác minh");
      const body = new FormData();
      body.append("image", await captureFrame(), "frame.jpg");
      const key = pending.get(action) ?? crypto.randomUUID();
      pending.set(action, key);
      const { data, response } = await send("POST", body, button.dataset.url, key);
      if (response.status < 500) pending.delete(action);
      score.textContent = Number.isFinite(data.similarity) ? data.similarity.toFixed(4) : "—";
      faceStatus(data.verified === true ? "Đã xác minh" : "Không xác minh được", data.verified === true ? "success" : "danger");
      showResult(data.message ?? data.error?.message ?? "Không thể ghi chấm công. Hãy thử lại.", response.ok ? "success" : "danger");
      if (data.today) renderToday(data.today);
      else if (response.status === 409) await updateToday(true);
    }));
  }

  if (today) {
    renderToday(today);
    setInterval(() => { if (!document.hidden && !busy) updateToday(); }, 15000);
  }

  revoke?.addEventListener("click", async () => {
    if (!await confirmAction("Thu hồi mẫu khuôn mặt hiện tại của nhân viên này?", { destructive: true })) return;
    await process(revoke, async () => {
      const { data, response } = await send("DELETE");
      if (response.ok) {
        hasProfile = false;
        faceStatus("Chưa có mẫu khuôn mặt");
      }
      showResult(response.ok ? "Đã thu hồi mẫu." : data.error?.message ?? "Chưa thể thu hồi mẫu.", response.ok ? "success" : "danger");
    });
  });

  refresh();
}
