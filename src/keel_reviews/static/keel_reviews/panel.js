/*
  The staff pages of keel_reviews. Every form here also works without this script; with it, a status button changes
  its row in place, a long text unfolds, the bulk bar counts, and deleting asks first.
*/
(function () {
  "use strict";

  function note(row, text, bad, undo) {
    var line = row.querySelector("[data-krp-note]");
    line.classList.toggle("is-bad", !!bad);
    line.textContent = text;
    if (!undo) return;
    var button = document.createElement("button");
    button.type = "button";
    button.className = "krp-button";
    button.textContent = "Undo";
    button.addEventListener("click", undo);
    line.appendChild(button);
    button.focus({ preventScroll: true });
  }

  function send(form, status) {
    var body = new FormData(form);
    body.set("status", status);
    return fetch(form.action, {
      method: "POST", body: body, credentials: "same-origin", headers: { Accept: "application/json" }
    }).then(function (response) {
      // A finished session answers with the sign-in page, not with JSON.
      var json = (response.headers.get("Content-Type") || "").indexOf("application/json") === 0;
      if (response.redirected || !json) throw new Error("Not saved. Reload the page, sign in again if it asks, and retry.");
      return response.json();
    }).then(function (answer) {
      if (!answer.ok) throw new Error(answer.message || "Not saved. Reload the page and retry.");
      return answer;
    }, function (error) {
      throw error instanceof TypeError ? new Error("Not saved. Check the connection and retry.") : error;
    });
  }

  function decide(row, form, status, undoing) {
    if (row.getAttribute("aria-busy") === "true") return;
    var before = row.dataset.status;
    row.setAttribute("aria-busy", "true");
    send(form, status).then(function (answer) {
      row.dataset.status = answer.status;
      row.querySelector("[data-krp-label]").textContent = answer.label;
      Object.keys(answer.counts).forEach(function (key) {
        document.querySelectorAll('[data-krp-count="' + key + '"]').forEach(function (count) {
          count.textContent = answer.counts[key];
        });
      });
      row.classList.toggle("is-decided", !undoing);
      var choice = row.querySelector("[data-krp-choice]");
      if (choice) choice.checked = false;
      if (undoing) {
        note(row, "");
        var first = Array.prototype.find.call(form.querySelectorAll("button"), function (b) { return b.offsetParent; });
        if (first) first.focus({ preventScroll: true });
      } else {
        note(row, "Saved.", false, function () { decide(row, form, before, true); });
      }
      tally();
    }).catch(function (error) {
      note(row, error.message, true);
    }).then(function () {
      row.removeAttribute("aria-busy");
    });
  }

  function choices() {
    return Array.prototype.slice.call(document.querySelectorAll("[data-krp-choice]")).filter(function (box) {
      return !box.closest(".is-decided");
    });
  }

  function tally() {
    var all = document.querySelector("[data-krp-choose-all]");
    if (!all) return;
    var boxes = choices(), chosen = boxes.filter(function (box) { return box.checked; }).length;
    all.checked = chosen > 0 && chosen === boxes.length;
    all.indeterminate = chosen > 0 && chosen < boxes.length;
    document.querySelector("[data-krp-chosen]").textContent = chosen ? chosen + " chosen" : "Choose all on this page";
  }

  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (form.matches("[data-krp-status]") && event.submitter) {
      event.preventDefault();
      decide(form.closest("[data-krp-row]"), form, event.submitter.value, false);
      return;
    }
    var question = form.getAttribute("data-krp-confirm");
    if (form.matches("[data-krp-bulk]") && form.elements.action.value === "delete") {
      question = "Delete the chosen ones for good? Their replies and pictures go with them.";
    }
    if (question && !window.confirm(question)) event.preventDefault();
  });

  document.addEventListener("change", function (event) {
    var field = event.target;
    if (field.matches("[data-krp-submit]")) field.form.submit();
    if (field.matches("[data-krp-choose-all]")) choices().forEach(function (box) { box.checked = field.checked; });
    if (field.matches("[data-krp-choose-all], [data-krp-choice]")) tally();
  });

  document.addEventListener("click", function (event) {
    var more = event.target.closest("[data-krp-more]");
    if (!more) return;
    var open = more.getAttribute("aria-expanded") !== "true";
    more.setAttribute("aria-expanded", String(open));
    more.textContent = open ? "Show less" : "Show all of it";
    document.getElementById(more.getAttribute("aria-controls")).classList.toggle("is-folded", !open);
  });

  document.querySelectorAll("[data-krp-body]").forEach(function (body) {
    body.classList.add("is-folded");
    if (body.scrollHeight > body.clientHeight + 2) {
      body.parentNode.querySelector("[data-krp-more]").hidden = false;
    } else {
      body.classList.remove("is-folded");
    }
  });
  tally();
})();
