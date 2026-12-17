const { sessionUrl, loginUrl, replacedUrl } = document.body.dataset;
let checking = false;

async function checkSession() {
  if (document.hidden || checking) return;

  checking = true;
  try {
    const response = await fetch(sessionUrl, {
      cache: "no-store",
      signal: AbortSignal.timeout(4000),
    });
    if (response.status === 401) {
      clearInterval(poll);
      window.dispatchEvent(new Event("facetrack:session-ended"));
      const result = await response.json().catch(() => ({}));
      location.replace(result.error?.code === "SESSION_REPLACED" ? replacedUrl : loginUrl);
    }
  } catch {
    // Retry transient network failures on the next poll.
  } finally {
    checking = false;
  }
}

const poll = setInterval(checkSession, 5000);
document.addEventListener("visibilitychange", checkSession);
checkSession();
