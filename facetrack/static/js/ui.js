(() => {
  const stack = document.querySelector("[data-toast-stack]");
  const dialog = document.querySelector("[data-confirm-dialog]");
  const navButton = document.querySelector("[data-mobile-navigation]");
  const sidebar = document.getElementById("main-navigation");
  const pendingForms = new Map();

  function setupToast(toast) {
    const close = toast.querySelector("[data-toast-close]");
    close.hidden = false;
    close.addEventListener("click", () => {
      toast.remove();
      if (document.activeElement === document.body) document.getElementById("main-content").focus();
    });
  }

  function notify(message, tone = "info", { announce = true } = {}) {
    if (!stack || !message) return;
    const toast = document.createElement("div");
    toast.className = "ui-toast";
    toast.dataset.tone = tone;
    const text = document.createElement("p");
    text.textContent = message;
    if (announce) text.setAttribute("role", tone === "danger" ? "alert" : "status");
    else text.setAttribute("aria-hidden", "true");
    const close = document.createElement("button");
    close.type = "button";
    close.dataset.toastClose = "";
    close.setAttribute("aria-label", "Đóng thông báo");
    close.textContent = "×";
    toast.append(text, close);
    setupToast(toast);
    stack.prepend(toast);
  }

  function confirmAction(message, { destructive = false } = {}) {
    if (!dialog?.showModal) return Promise.resolve(window.confirm(message));
    if (dialog.open) return Promise.resolve(false);
    dialog.querySelector("[data-confirm-description]").textContent = message;
    dialog.querySelector("[data-confirm-button]").classList.toggle("btn-danger", destructive);
    const previous = document.activeElement;
    dialog.returnValue = "";
    return new Promise((resolve) => {
      dialog.addEventListener("close", () => {
        if (previous?.isConnected) previous.focus();
        resolve(dialog.returnValue === "confirm");
      }, { once: true });
      dialog.showModal();
    });
  }

  stack?.querySelectorAll(".ui-toast").forEach(setupToast);
  window.FaceTrackUI = { confirm: confirmAction, notify };

  document.querySelectorAll("[data-password-toggle]").forEach((button) => {
    const input = document.getElementById(button.getAttribute("aria-controls"));
    if (!input) return;
    button.hidden = false;
    button.addEventListener("click", () => {
      const visible = input.type === "password";
      input.type = visible ? "text" : "password";
      button.setAttribute("aria-pressed", String(visible));
    });
  });

  function toggleNav(open) {
    sidebar.classList.toggle("mobile-open", open);
    navButton.setAttribute("aria-expanded", String(open));
    navButton.setAttribute("aria-label", open ? "Đóng điều hướng" : "Mở điều hướng");
  }

  if (navButton && sidebar) {
    document.body.classList.add("has-mobile-navigation");
    navButton.hidden = false;
    navButton.addEventListener("click", () => toggleNav(navButton.getAttribute("aria-expanded") !== "true"));
    sidebar.addEventListener("click", (event) => {
      if (event.target.closest("a")) toggleNav(false);
    });
  }

  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    const account = document.querySelector("[data-account-menu][open]");
    if (account) {
      account.open = false;
      account.querySelector("summary").focus();
    }
    if (navButton?.getAttribute("aria-expanded") === "true") {
      toggleNav(false);
      navButton.focus();
    }
  });

  document.addEventListener("click", (event) => {
    const account = document.querySelector("[data-account-menu][open]");
    if (account && !account.contains(event.target)) account.open = false;
    const button = event.target.closest("[data-disclosure]");
    if (!button) return;
    const target = document.getElementById(button.getAttribute("aria-controls"));
    if (!target) return;
    const open = target.hidden;
    target.hidden = !open;
    button.setAttribute("aria-expanded", String(open));
    if (open) target.querySelector("input:not([type='hidden'])")?.focus();
  });

  document.addEventListener("submit", (event) => {
    const form = event.target;
    const button = event.submitter;
    const label = form.dataset.loadingLabel;
    if (event.defaultPrevented || !label || !button) return;
    if (pendingForms.has(form)) {
      event.preventDefault();
      return;
    }
    pendingForms.set(form, { button, content: [...button.childNodes] });
    button.textContent = label;
    button.setAttribute("aria-disabled", "true");
    button.setAttribute("aria-busy", "true");
    button.classList.add("is-loading");
  });

  window.addEventListener("pageshow", () => {
    for (const [form, { button, content }] of pendingForms) {
      button.replaceChildren(...content);
      button.removeAttribute("aria-disabled");
      button.removeAttribute("aria-busy");
      button.classList.remove("is-loading");
      pendingForms.delete(form);
    }
  });
})();
