/* Couple match chat: live two-way conversation with the real partner.
 * No agent, no delay; typing indicator relayed over the ws. Excerpts shared from
 * bot chats arrive here as messages marked is_shared_excerpt. */
(function () {
  var root = document.getElementById("chat");
  if (!root) return;
  var matchId = Number(root.dataset.matchId);
  var list = document.getElementById("message-list");
  var typingEl = document.getElementById("typing-indicator");
  var errorEl = document.getElementById("chat-error");
  var form = document.getElementById("chat-form");
  var input = document.getElementById("chat-input");
  var seen = {};
  var ws = null;
  var attempt = 0;
  var typingTimer = null;

  function showError(t) { errorEl.textContent = t || ""; errorEl.hidden = !t; }
  function scrollDown() { list.scrollTop = list.scrollHeight; }
  function setTyping(on) { typingEl.hidden = !on; }

  Array.prototype.forEach.call(list.children, function (li) {
    var m = /^msg-(\d+)$/.exec(li.id);
    if (m) seen[m[1]] = li;
  });

  function addMessage(from, text, id, shared) {
    if (id != null && seen[id]) return seen[id];
    var li = document.createElement("li");
    li.className = "msg " + from + (shared ? " shared-excerpt" : "");
    li.dataset.from = from;
    if (id != null) { li.id = "msg-" + id; seen[id] = li; }
    else { li.dataset.pending = "true"; li.dataset.text = text; }
    var bubble = document.createElement("span");
    bubble.className = "bubble";
    bubble.textContent = text; // textContent only
    li.appendChild(bubble);
    list.appendChild(li);
    scrollDown();
    return li;
  }

  function addMoment(text, type, id) {
    if (id != null && seen[id]) return;
    var li = document.createElement("li");
    li.className = "moment";
    if (id != null) { li.id = "msg-" + id; seen[id] = li; }
    if (type) li.dataset.momentType = type;
    li.textContent = text;
    list.appendChild(li);
    scrollDown();
  }

  function loadHistory() {
    return fetch("/matches/" + matchId + "/messages", { credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : { messages: [] }; })
      .then(function (d) {
        d.messages.forEach(function (m) {
          if (m.from === "event") addMoment(m.text, m.moment_type, m.id);
          else addMessage(m.from, m.text, m.id, m.is_shared_excerpt);
        });
      })
      .catch(function () {});
  }

  function handle(d) {
    switch (d.type) {
      case "typing":
        setTyping(true);
        clearTimeout(typingTimer);
        typingTimer = setTimeout(function () { setTyping(false); }, 4000);
        break;
      case "message":
        setTyping(false);
        showError("");
        if (d.from === "user") {
          // Adopt a pending local echo.
          var cand = list.querySelectorAll("li.msg.user[data-pending='true']");
          for (var i = 0; i < cand.length; i++) {
            if (cand[i].dataset.text === d.text) {
              cand[i].removeAttribute("data-pending");
              cand[i].id = "msg-" + d.id;
              seen[d.id] = cand[i];
              return;
            }
          }
          addMessage("user", d.text, d.id, d.is_shared_excerpt);
        } else {
          addMessage("partner", d.text, d.id, d.is_shared_excerpt);
        }
        break;
      case "error":
        showError(d.error);
        break;
    }
  }

  function connect() {
    var proto = location.protocol === "https:" ? "wss://" : "ws://";
    ws = new WebSocket(proto + location.host + "/ws/couple-chat/" + matchId);
    ws.onopen = function () {
      attempt = 0;
      showError("");
      loadHistory();
    };
    ws.onmessage = function (e) {
      var d;
      try { d = JSON.parse(e.data); } catch (_) { return; }
      handle(d);
    };
    ws.onclose = function (e) {
      setTyping(false);
      if (e.code === 4401) { location.href = "/onboarding"; return; }
      if (e.code === 4403) { showError("This chat is not available."); return; }
      var delay = Math.min(15000, 1000 * Math.pow(2, attempt++));
      showError("Disconnected. Reconnecting in " + Math.round(delay / 1000) + "s...");
      setTimeout(connect, delay);
    };
  }

  form.addEventListener("submit", function (ev) {
    ev.preventDefault();
    var text = input.value.trim();
    if (!text) return;
    if (!ws || ws.readyState !== WebSocket.OPEN) { showError("Not connected. Reconnecting..."); return; }
    ws.send(JSON.stringify({ text: text }));
    addMessage("user", text, null);
    input.value = "";
    showError("");
  });

  // Relay typing (input pauses) to the partner.
  var lastSent = 0;
  input.addEventListener("input", function () {
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    var now = Date.now();
    if (now - lastSent > 1500) {
      lastSent = now;
      ws.send(JSON.stringify({ typing: true }));
    }
  });

  scrollDown();
  loadHistory().then(connect);
})();
