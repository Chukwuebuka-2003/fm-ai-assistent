// FM AI Assistent — Python rewrite client glue.
//
// - Wires HTMX-driven forms (filter auto-submit via debounce).
// - Opens and closes <dialog> modals for player/staff detail panels.
// - Streams chat responses via EventSource and resolves approval prompts.
// Kept dependency-free; everything else is plain HTML or HTMX attributes.

(function () {
  "use strict";

  function ready(fn) {
    if (document.readyState !== "loading") fn();
    else document.addEventListener("DOMContentLoaded", fn);
  }

  ready(function () {
    document.addEventListener("htmx:afterRequest", function (event) {
      if (event.detail.pathInfo && event.detail.pathInfo.path === "/snapshot/refresh") {
        // Refresh the status banner after a load, then reload to refresh tables.
        if (event.detail.successful) {
          setTimeout(function () { window.location.reload(); }, 600);
        }
      }
    });

    document.addEventListener("click", function (event) {
      var opener = event.target.closest("[data-open-dialog]");
      if (opener) {
        var target = document.getElementById(opener.getAttribute("data-open-dialog"));
        if (target && typeof target.showModal === "function") target.showModal();
        return;
      }
      var closer = event.target.closest("[data-close-dialog]");
      if (closer) {
        var dlg = closer.closest("dialog");
        if (dlg) dlg.close();
      }
    });

    document.querySelectorAll("dialog.modal").forEach(function (dlg) {
      dlg.addEventListener("click", function (event) {
        if (event.target === dlg) dlg.close();
      });
    });

    document.querySelectorAll("[data-chat-stream]").forEach(setupChat);
  });

  function setupChat(form) {
    var log = form.querySelector("[data-chat-log]");
    var input = form.querySelector("textarea");
    var sendBtn = form.querySelector("[data-chat-send]");
    var stopBtn = form.querySelector("[data-chat-stop]");
    var provider = form.getAttribute("data-provider") || "codex";
    var conversation = form.getAttribute("data-conversation") || "";
    var source = null;

    if (!log) return;

    function append(role, text) {
      var node = document.createElement("div");
      node.className = "chat-message " + role;
      node.textContent = text;
      log.appendChild(node);
      log.scrollTop = log.scrollHeight;
      return node;
    }

    function setRunning(running) {
      if (sendBtn) sendBtn.disabled = running;
      if (stopBtn) stopBtn.disabled = !running;
      if (input) input.disabled = running;
    }

    function submit(event) {
      event.preventDefault();
      if (!input || !input.value.trim()) return;
      var prompt = input.value.trim();
      append("user", prompt);
      input.value = "";
      setRunning(true);
      var url = "/assistant/" + provider + "/stream?conversation=" + encodeURIComponent(conversation);
      if (source) source.close();
      source = new EventSource(url + "&prompt=" + encodeURIComponent(prompt));
      var currentAssistant = null;
      source.onmessage = function (evt) {
        try {
          var payload = JSON.parse(evt.data);
          if (payload.type === "assistant_delta") {
            if (!currentAssistant) currentAssistant = append("assistant", "");
            currentAssistant.textContent += payload.text;
            log.scrollTop = log.scrollHeight;
          } else if (payload.type === "assistant_complete") {
            currentAssistant = append("assistant", payload.text || "");
          } else if (payload.type === "tool") {
            append("tool", "[" + (payload.label || "tool") + "] " + (payload.details || ""));
          } else if (payload.type === "approval_request") {
            renderApproval(payload);
          } else if (payload.type === "turn_completed") {
            setRunning(false);
            source.close();
            source = null;
          } else if (payload.type === "error") {
            append("system", "Error: " + payload.message);
            setRunning(false);
            source.close();
            source = null;
          }
        } catch (err) {
          append("system", "Failed to parse stream event");
        }
      };
      source.onerror = function () {
        setRunning(false);
        if (source) { source.close(); source = null; }
      };
    }

    function renderApproval(payload) {
      var node = document.createElement("div");
      node.className = "approval";
      node.innerHTML =
        '<div><strong>' + payload.kind + '</strong> &middot; ' +
        (payload.description || payload.command || "") + '</div>' +
        '<div class="actions">' +
        '<button class="btn" data-decision="deny">Deny</button>' +
        '<button class="btn primary" data-decision="allow_once">Allow once</button>' +
        '<button class="btn primary" data-decision="allow_session">Allow for session</button>' +
        '</div>';
      node.querySelectorAll("button").forEach(function (btn) {
        btn.addEventListener("click", function () {
          fetch("/assistant/" + provider + "/approval", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({request_id: payload.request_id, decision: btn.dataset.decision}),
          });
          node.remove();
        });
      });
      log.appendChild(node);
    }

    form.addEventListener("submit", submit);
    if (stopBtn) stopBtn.addEventListener("click", function () {
      if (source) { source.close(); source = null; }
      setRunning(false);
      append("system", "Stopped");
    });
  }
})();
