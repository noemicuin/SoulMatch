(function () {
  var root = document.getElementById("chat");
  if (!root) return;
  var matchId = Number(root.dataset.matchId);
  var ghosted = root.dataset.ghosted === "true";
  var closed = root.dataset.closed === "true";
  var closedEl = document.getElementById("chat-closed");
  var list = document.getElementById("message-list");
  var typingEl = document.getElementById("typing-indicator");
  var errorEl = document.getElementById("chat-error");
  var form = document.getElementById("chat-form");
  var input = document.getElementById("chat-input");
  var shareForm = document.getElementById("share-form");
  var shareText = document.getElementById("share-text");
  var shareStatus = document.getElementById("share-status");
  var seen = {};
  var tz = "";
  try { tz = Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch (_) {}
  var ws = null;
  var attempt = 0;

  function showError(t) { errorEl.textContent = t || ""; errorEl.hidden = !t; }
  function scrollDown() { list.scrollTop = list.scrollHeight; }
  function setTyping(on) { typingEl.hidden = !on; }

  // Register ids of items already rendered by the server.
  Array.prototype.forEach.call(list.children, function (li) {
    var m = /^msg-(\d+)$/.exec(li.id);
    if (m) seen[m[1]] = li;
  });

  function addShareButton(li, text) {
    var b = document.createElement("button");
    b.type = "button";
    b.className = "share-btn";
    b.title = "Share with partner";
    b.textContent = "Share";
    b.dataset.text = text;
    li.appendChild(b);
  }

  function lastUserMsg() {
    var items = list.querySelectorAll("li.msg.user");
    return items.length ? items[items.length - 1] : null;
  }

  function setStatus(li, kind) {
    if (!li) return;
    var s = li.querySelector(".status");
    if (!s) {
      s = document.createElement("span");
      s.className = "status";
      var btn = li.querySelector(".share-btn");
      li.insertBefore(s, btn);
    }
    s.dataset.status = kind;
    s.textContent = kind === "read" ? "Read" : "Delivered";
  }

  function closeChat() {
    closed = true;
    form.hidden = true;
    closedEl.hidden = false;
    setTyping(false);
    if (ws) { ws.onclose = null; ws.close(); }
  }

  function addMoment(text, type, id) {
    if (id != null) {
      if (seen[id]) return;
    }
    var li = document.createElement("li");
    li.className = "moment";
    if (id != null) { li.id = "msg-" + id; seen[id] = li; }
    if (type) li.dataset.momentType = type;
    li.textContent = text; // textContent only
    list.appendChild(li);
    scrollDown();
    if (type === "unmatched") closeChat();
  }

  function addMessage(from, text, id) {
    if (id != null && seen[id]) return seen[id];
    if (from === "user" && id != null) {
      // Adopt a locally appended message that is still waiting for its id.
      var pending = null;
      var cand = list.querySelectorAll("li.msg.user[data-pending='true']");
      for (var i = 0; i < cand.length; i++) {
        if (cand[i].dataset.text === text) { pending = cand[i]; break; }
      }
      if (pending) {
        pending.removeAttribute("data-pending");
        pending.id = "msg-" + id;
        seen[id] = pending;
        return pending;
      }
    }
    var li = document.createElement("li");
    li.className = "msg " + from;
    li.dataset.from = from;
    if (id != null) { li.id = "msg-" + id; seen[id] = li; }
    else { li.dataset.pending = "true"; li.dataset.text = text; }
    var bubble = document.createElement("span");
    bubble.className = "bubble";
    bubble.textContent = text; // textContent only
    li.appendChild(bubble);
    addShareButton(li, text);
    list.appendChild(li);
    scrollDown();
    return li;
  }

  function loadHistory() {
    return fetch("/matches/" + matchId + "/messages", { credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : { messages: [] }; })
      .then(function (d) {
        if (d.ghosted) ghosted = true;
        d.messages.forEach(function (m) {
          if (m.from === "event") addMoment(m.text, m.moment_type, m.id);
          else addMessage(m.from, m.text, m.id);
        });
      })
      .catch(function () {});
  }

  function handle(d) {
    switch (d.type) {
      case "typing": setTyping(true); break;
      case "delivered": setStatus(lastUserMsg(), "delivered"); break;
      case "read": setStatus(lastUserMsg(), "read"); break;
      case "message":
        setTyping(false);
        showError("");
        addMessage("bot", d.text, d.id);
        break;
      case "moment":
        setTyping(false);
        addMoment(d.text, d.moment_type, null);
        break;
      case "error":
        setTyping(false);
        showError(d.error);
        break;
    }
  }

  function connect() {
    var proto = location.protocol === "https:" ? "wss://" : "ws://";
    ws = new WebSocket(proto + location.host + "/ws/bot-chat/" + matchId);
    ws.onopen = function () {
      attempt = 0;
      showError("");
      loadHistory(); // recover anything missed; seen[] dedupes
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
      var delay = Math.min(30000, 1000 * Math.pow(2, attempt++));
      showError("Disconnected. Reconnecting in " + Math.round(delay / 1000) + "s...");
      setTimeout(connect, delay);
    };
  }

  form.addEventListener("submit", function (ev) {
    ev.preventDefault();
    var text = input.value.trim();
    if (!text) return;
    if (!ws || ws.readyState !== WebSocket.OPEN) { showError("Not connected. Reconnecting..."); return; }
    ws.send(JSON.stringify({ text: text, tz: tz }));
    addMessage("user", text, null);
    input.value = "";
    showError("");
  });

  // Share-excerpt
  list.addEventListener("click", function (ev) {
    var btn = ev.target.closest ? ev.target.closest(".share-btn") : null;
    if (!btn) return;
    shareText.value = btn.dataset.text || "";
    shareStatus.hidden = true;
    shareForm.hidden = false;
    shareText.focus();
  });
  document.getElementById("share-cancel").addEventListener("click", function () {
    shareForm.hidden = true;
    shareStatus.hidden = true;
  });
  function shareMsg(t) { shareStatus.textContent = t; shareStatus.hidden = !t; }
  shareForm.addEventListener("submit", function (ev) {
    ev.preventDefault();
    var text = shareText.value.trim();
    if (!text) { shareMsg("Nothing to share."); return; }
    fetch("/couple/share-excerpt", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ match_id: matchId, text: text })
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (b) {
        if (r.ok) {
          shareText.value = "";
          shareForm.hidden = true;
          shareMsg("Shared in your chat with your partner.");
          var a = document.createElement("a");
          a.href = "/chat/" + b.partner_match_id;
          a.textContent = " Open it";
          shareStatus.appendChild(a);
          shareStatus.hidden = false;
        }
        else shareMsg(typeof b.detail === "string" ? b.detail : "Could not share.");
      });
    }).catch(function () { shareMsg("Could not share."); });
  });

  scrollDown();
  loadHistory().then(function () { if (!closed) connect(); });
})();
