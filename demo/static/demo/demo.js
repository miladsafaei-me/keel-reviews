/* The reference script of the review form: the anti-spam bundle, conditional questions, picture limits, replies,
   the order and filters of the list, votes and reports. */
(function () {
  "use strict";
  var form = document.querySelector("[data-demo-form]");
  var status = form.querySelector("[role='status']");
  var started = 0;
  var field = function (name) { return form.elements[name]; };

  function arm() {
    fetch(form.dataset.demoList + "?form=1&target=" + encodeURIComponent(field("target").value))
      .then(function (response) { return response.json(); })
      .then(function (answer) {
        var captcha = answer.antispam.captcha;
        field("form_token").value = answer.antispam.form_token;
        field("captcha_token").value = captcha.token;
        field("captcha").value = "";
        started = started || Date.now();
        var picture = new Image(captcha.img_w, captcha.img_h);
        picture.src = captcha.image;
        picture.alt = "What is " + captcha.a + " " + (captcha.op === "-" ? "minus" : "plus") + " " + captcha.b + "?";
        form.querySelector("[data-demo-sum]").replaceChildren(picture);
      });
  }

  /* A question with a condition shows only after its answer; a hidden or reply-only field is disabled, not sent. */
  function refresh() {
    var replying = field("parent").value !== "";
    form.querySelectorAll("[data-demo-top-only]").forEach(function (block) {
      var when = block.dataset.demoWhen;
      var off = replying || Boolean(when && field(when).value !== block.dataset.demoWhenValue);
      block.hidden = off;
      if (block.matches("fieldset")) block.disabled = off;
      block.querySelectorAll("input, select").forEach(function (input) { input.disabled = off; });
    });
  }

  function pictureProblem() {
    var block = form.querySelector("[data-demo-pictures]");
    if (!block || block.hidden) return "";
    var files = Array.from(block.querySelectorAll("input")).flatMap(function (input) { return Array.from(input.files); });
    if (files.length > Number(block.dataset.demoMax)) return "Add up to " + block.dataset.demoMax + " pictures.";
    var tooBig = files.some(function (file) { return file.size > Number(block.dataset.demoMaxMb) * 1048576; });
    return tooBig ? "Each picture can be up to " + block.dataset.demoMaxMb + " MB." : "";
  }

  function mark(names) {
    form.querySelectorAll("[aria-invalid]").forEach(function (node) { node.removeAttribute("aria-invalid"); });
    names.forEach(function (name) {
      var input = form.querySelector("[name='" + name + "']");
      if (input) (input.closest(".demo-stars") || input).setAttribute("aria-invalid", "true");
    });
  }

  function reply(id, name) {
    field("parent").value = id;
    form.querySelector("[data-demo-replying]").hidden = !id;
    form.querySelector("[data-demo-replying-text]").textContent = id ? "Replying to " + name : "";
    refresh();
  }

  form.addEventListener("change", refresh);
  form.addEventListener("submit", function (event) {
    event.preventDefault();
    var missing = Array.from(form.elements).filter(function (input) { return input.willValidate && !input.checkValidity(); });
    var problem = missing.length ? "Check the marked fields." : pictureProblem();
    mark(missing.map(function (input) { return input.name; }));
    status.textContent = problem || "Sending...";
    if (problem) {
      if (missing.length) missing[0].focus();
      return;
    }
    field("elapsed").value = Date.now() - started;
    fetch(form.action, { method: "POST", body: new FormData(form) })
      .then(function (response) { return response.json(); })
      .then(function (answer) {
        status.textContent = answer.message;
        mark(Object.keys(answer.errors));
        if (answer.ok) { form.reset(); reply("", ""); started = 0; }
        arm();
      })
      .catch(function () { status.textContent = "No connection. Try again in a minute."; });
  });
  document.addEventListener("click", function (event) {
    var button = event.target.closest("[data-demo-reply]");
    if (button) { reply(button.dataset.demoReply, button.dataset.demoName); field("body").focus(); }
    if (event.target.closest("[data-demo-cancel]")) reply("", "");
  });

  /* Order and filters work on the entries already in the page, so they make no address. No stars comes last. */
  var tools = document.querySelector("[data-demo-tools]");
  if (tools) {
    var list = document.querySelector("[data-demo-entries]");
    var value = function (item, name) { return Number(item.getAttribute("data-demo-" + name)); };
    var orders = {
      newest: function () { return 0; },
      highest: function (a, b) { return value(b, "rating") - value(a, "rating"); },
      lowest: function (a, b) { return (value(a, "rating") || 6) - (value(b, "rating") || 6); },
      helpful: function (a, b) { return value(b, "votes") - value(a, "votes"); }
    };
    tools.hidden = false;
    tools.addEventListener("change", function () {
      var stars = tools.querySelector("[data-demo-stars]");
      var verified = tools.querySelector("[data-demo-verified]").checked;
      var order = orders[tools.querySelector("[data-demo-sort]").value];
      var shown = 0;
      Array.from(list.children)
        .sort(function (a, b) { return order(a, b) || value(b, "time") - value(a, "time"); })
        .forEach(function (item) {
          item.hidden = Boolean(stars && stars.value && item.dataset.demoRating !== stars.value) ||
            (verified && !item.hasAttribute("data-demo-is-verified"));
          if (!item.hidden) shown += 1;
          list.appendChild(item);
        });
      document.querySelector("[data-demo-none]").hidden = shown > 0;
    });
  }

  document.addEventListener("click", function (event) {
    var button = event.target.closest("[data-demo-helpful], [data-demo-report]");
    if (!button) return;
    var box = button.closest("[data-demo-vote]");
    var helpful = button.hasAttribute("data-demo-helpful");
    var data = new FormData();
    data.append("kind", helpful ? "helpful" : "report");
    data.append("on", helpful && button.getAttribute("aria-pressed") === "true" ? "0" : "1");
    button.disabled = true;
    fetch(box.dataset.demoVote, { method: "POST", body: data })
      .then(function (response) { return response.json(); })
      .then(function (answer) {
        box.querySelector("[data-demo-vote-status]").textContent = answer.message;
        button.disabled = answer.ok && !helpful;
        if (!answer.ok || !helpful) return;
        button.setAttribute("aria-pressed", String(answer.on));
        box.querySelector("[data-demo-count]").textContent = answer.helpful;
        var item = box.closest("[data-demo-votes]");
        if (item && !box.closest(".demo-list--replies")) item.setAttribute("data-demo-votes", answer.helpful);
      })
      .catch(function () {
        button.disabled = false;
        box.querySelector("[data-demo-vote-status]").textContent = "No connection. Try again in a minute.";
      });
  });
  refresh();
  arm();
})();
