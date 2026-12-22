/* The reference script of the review form: the anti-spam bundle, conditional questions, picture limits, replies. */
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
  refresh();
  arm();
})();
