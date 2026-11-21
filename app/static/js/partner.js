(function () {
  var root = document.getElementById("partner-chat");
  if (!root) return;
  var myId = Number(root.dataset.userId);
  var list = document.getElementById("partner-messages");
  var statusEl = document.getElementById("partner-status");
  var waitingEl = document.getElementById("partner-waiting");
  var errorEl = document.getElementById("partner-error");
  var form = document.getElementById("partner-form");
  var input = document.getElementById("partner-input");
  var seen = {};
  var ws = null;
  var attempt = 0;

  function setStatus(t) { statusEl.textContent = t; }
  function showError(t) { errorEl.textContent = t; errorEl.hidden = !t; }

  function addMessage(m) {
    if (seen[m.id]) return;
    seen[m.id] = true;
    var li = document.createElement("li");
    li.className = "partner-msg " + (m.sender_id === myId ? "mine" : "theirs") +
      (m.is_shared_excerpt ? " shared-excerpt" : "");
    if (m.is_shared_excerpt) {
      var label = document.createElement("span");
      label.className = "excerpt-label";
      label.textContent = "Shared from a match chat";
      li.appendChild(label);
    }
    var body = document.createElement("span");
    body.textContent = m.text; // textContent: never interpret message text as HTML
    li.appendChild(body);
    list.appendChild(li);
    list.scrollTop = list.scrollHeight;
    if (m.sender_id !== myId) waitingEl.hidden = true;
  }

  function loadHistory() {
    return fetch("/partner/history", { credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : { messages: [] }; })
      .then(function (d) { d.messages.forEach(addMessage); })
      .catch(function () {});
  }

  function connect() {
    var proto = location.protocol === "https:" ? "wss://" : "ws://";
    ws = new WebSocket(proto + location.host + "/ws/partner");
    ws.onopen = function () {
      attempt = 0;
      setStatus("Connected");
      loadHistory(); // fill anything missed while disconnected; seen[] dedups
    };
    ws.onmessage = function (e) {
      var d;
      try { d = JSON.parse(e.data); } catch (_) { return; }
      if (d.type === "message") { showError(""); addMessage(d); }
      else if (d.type === "error") {
        showError(d.error);
        if (/not joined/i.test(d.error)) waitingEl.hidden = false;
      }
    };
    ws.onclose = function (e) {
      if (e.code === 4401) { location.href = "/onboarding"; return; }
      var delay = Math.min(30000, 1000 * Math.pow(2, attempt++));
      setStatus("Disconnected. Reconnecting in " + Math.round(delay / 1000) + "s...");
      setTimeout(connect, delay);
    };
  }

  form.addEventListener("submit", function (ev) {
    ev.preventDefault();
    var text = input.value.trim();
    if (!text) return;
    if (!ws || ws.readyState !== WebSocket.OPEN) { showError("Not connected. Reconnecting..."); return; }
    ws.send(JSON.stringify({ text: text }));
    input.value = "";
  });

  loadHistory().then(connect);
})();
