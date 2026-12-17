const confirmed = new WeakSet();
const awaitingConfirmation = new WeakSet();

document.addEventListener("submit", async (event) => {
  const form = event.target;
  if (confirmed.delete(form)) return;

  let message = form.dataset.confirm;
  let destructive = form.dataset.destructive === "true";
  if (form.dataset.currentActive !== undefined) {
    const active = form.elements.is_active.checked;
    if (active !== (form.dataset.currentActive === "true")) {
      message = active ? "Mở khóa tài khoản nhân viên?" : "Khóa tài khoản và thu hồi phiên đăng nhập hiện tại?";
      destructive = !active;
    }
  }
  if (!message && form.dataset.currentUsername !== undefined
      && form.elements.username.value.trim().toLowerCase() !== form.dataset.currentUsername) {
    message = "Đổi tên đăng nhập và thu hồi phiên đăng nhập hiện tại?";
  }
  if (!message) return;

  event.preventDefault();
  if (awaitingConfirmation.has(form)) return;
  awaitingConfirmation.add(form);
  const approved = await window.FaceTrackUI.confirm(message, { destructive });
  awaitingConfirmation.delete(form);
  if (approved && form.isConnected) {
    confirmed.add(form);
    form.requestSubmit(event.submitter ?? undefined);
    confirmed.delete(form);
  }
}, { capture: true });
