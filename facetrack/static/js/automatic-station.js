export function createAutomaticStation(ui) {
  const interval = Number(ui.root.dataset.autoInterval);
  const cooldown = Number(ui.root.dataset.autoCooldown);
  const width = Number(ui.root.dataset.autoWidth);
  const height = Number(ui.root.dataset.autoHeight);
  let enabled = true;
  let epoch = 0;
  let timer;
  let request;
  let audio;
  let stream;
  let sequence;
  let confirmed;
  let failures = 0;

  function display(state, message, tone) {
    ui.root.dataset.stationState = state;
    ui.show(message, tone);
  }

  function cancel() {
    epoch += 1;
    clearTimeout(timer);
    timer = undefined;
    request?.abort();
    stream = crypto.randomUUID();
    sequence = 0;
    confirmed = 0;
    failures = 0;
  }

  function schedule(ms = 0) {
    clearTimeout(timer);
    if (enabled && ui.ready()) timer = setTimeout(scan, ms);
    else timer = undefined;
  }

  function armAudio() {
    try {
      if (!audio && window.AudioContext) audio = new window.AudioContext();
      audio?.resume().catch(() => {});
    } catch {
      // Sound is optional.
    }
  }

  function notify() {
    if (audio?.state !== "running") return;
    try {
      const oscillator = audio.createOscillator();
      const gain = audio.createGain();
      oscillator.frequency.value = 660;
      gain.gain.value = 0.08;
      oscillator.connect(gain).connect(audio.destination);
      oscillator.start();
      oscillator.stop(audio.currentTime + 0.12);
    } catch {
      // A completed attendance mark is independent of audio.
    }
  }

  function toggle() {
    enabled = !enabled;
    cancel();
    ui.toggle.setAttribute("aria-pressed", String(enabled));
    ui.toggle.textContent = enabled ? "Tắt quét tự động" : "Bật quét tự động";
    display("WAITING", enabled ? "Sẵn sàng nhận diện" : "Đang ở chế độ quét thủ công");
    if (enabled) armAudio();
    ui.controls();
    schedule();
  }

  function resume() {
    if (timer === undefined && request === undefined && enabled && ui.ready()) {
      if (!stream) cancel();
      schedule();
    }
  }

  function handleError(status, data, retryAfter) {
    confirmed = 0;
    const code = data.error?.code;
    const description = data.error?.message;
    if ([401, 403].includes(status) || ["STATION_CLOSED", "STATION_REQUIRED"].includes(code)) {
      ui.close(status === 401);
      return 0;
    }
    if (code === "NO_FACE") display("WAITING", "Đặt một khuôn mặt trong khung.");
    else if (code === "UNKNOWN_FACE") display("UNKNOWN_FACE", "Không nhận diện được. Hãy kiểm tra sinh viên đã đăng ký khuôn mặt cho lớp này.");
    else if (code === "MULTIPLE_FACES") display("MULTIPLE_FACES", "Mỗi lần chỉ một sinh viên đứng trước camera.", "error");
    else if (status === 429 || status === 503) {
      display("WAITING", description ?? "Máy chủ đang bận. Đang chờ để thử lại.");
      return Math.max(1000, (Number(retryAfter) || 0) * 1000);
    } else display("FACE_DETECTED", description ?? "Chưa thể xác nhận khuôn mặt. Hãy thử lại.", "error");
    return interval;
  }

  async function scan() {
    timer = undefined;
    if (!enabled || !ui.ready()) return;
    if (!ui.take()) {
      schedule(interval);
      return;
    }
    const runningEpoch = epoch;
    const started = performance.now();
    let delay = interval;
    let cooling = false;
    const active = new AbortController();
    request = active;
    const timeout = setTimeout(() => active.abort(), 15000);
    const progress = setTimeout(() => {
      if (runningEpoch === epoch && !confirmed) display("RECOGNIZING", "Đang nhận diện…");
    }, 250);
    try {
      const known = confirmed;
      if (known >= ui.required - 1) display("SAVING", "Đang kiểm tra khung cuối và lưu điểm danh…");
      else if (!known) ui.root.dataset.stationState = "RECOGNIZING";
      const blob = await ui.frame(width, height);
      if (!blob || runningEpoch !== epoch) return;
      const body = new FormData();
      body.append("image", blob, "frame.jpg");
      body.append("stream", stream);
      body.append("sequence", ++sequence);
      const response = await fetch(ui.root.dataset.autoUrl, {
        method: "POST", body, signal: active.signal,
        headers: { "X-CSRFToken": ui.root.dataset.csrf, Accept: "application/json" },
      });
      const data = await response.json().catch(() => ({}));
      if (runningEpoch !== epoch) return;
      failures = 0;
      if (!response.ok) {
        delay = handleError(response.status, data, response.headers.get("Retry-After"));
      } else if (response.status === 202) {
        confirmed = data.confirmed;
        ui.required = data.required;
        display(data.state, confirmed ? "Đang xác nhận danh tính (" + confirmed + "/" + data.required + ")." :
          "Đã thấy khuôn mặt. Hãy giữ vị trí.");
      } else if (data.state === "COOLDOWN") {
        confirmed = 0;
        ui.root.dataset.stationState = "COOLDOWN";
        delay = Math.max(interval, data.wait_ms);
      } else if (data.state === "SUCCESS" || data.state === "ALREADY_CHECKED_IN") {
        confirmed = 0;
        ui.root.dataset.stationState = data.state;
        ui.result(data, data.state === "SUCCESS" ? "Điểm danh thành công · " + data.message : "Đã điểm danh");
        if (data.state === "SUCCESS") notify();
        cooling = true;
        delay = cooldown + (performance.now() - started);
        ui.refresh();
      } else {
        throw new Error("Invalid response");
      }
    } catch {
      if (runningEpoch !== epoch) return;
      // A new stream clears all prior server confirmations after a transport error.
      stream = crypto.randomUUID();
      sequence = 0;
      confirmed = 0;
      failures += 1;
      display("CONNECTION_ERROR", "Mất phản hồi. Đang kiểm tra kết nối và kết quả điểm danh.", "error");
      ui.refresh();
      delay = Math.min(8000, 1000 * 2 ** failures);
    } finally {
      clearTimeout(timeout);
      clearTimeout(progress);
      if (cooling && runningEpoch === epoch) ui.root.dataset.stationState = "COOLDOWN";
      request = undefined;
      ui.release();
      if (enabled && ui.ready()) {
        schedule(runningEpoch === epoch ? Math.max(0, delay - (performance.now() - started)) : 0);
      }
    }
  }

  ui.toggle.addEventListener("click", toggle);
  return { enabled: () => enabled, cancel, resume, armAudio, display };
}
