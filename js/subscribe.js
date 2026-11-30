/* The sign-up block's submit handler.
 *
 * SELF-CONTAINED ON PURPOSE
 * The homepage version calls EBF.showToast() out of js/shared.js. This runs on
 * department hubs, guides and 1,452 deal pages, and NONE of them load
 * shared.js -- a deal page loads only cookie-consent.js. Reaching for EBF here
 * would throw on every page it is meant to work on, and the block would look
 * fine right up until somebody typed an address into it.
 *
 * So it reports in its own line of text inside the panel, and it needs nothing
 * but the page it is on.
 *
 * WHERE THE ADDRESS GOES
 * To the sender-sync edge function, which writes it to newsletter_subscribers
 * and then tries to add it to the Brevo list. The database write is the one
 * that matters: the function returns ok when the address is stored even if the
 * Brevo sync fails, and the weekly digest reads the table directly rather than
 * the Brevo list. So a sign-up is never lost to an email-provider problem.
 *
 * The publishable Supabase key is not needed and not sent: sender-sync runs
 * with verify_jwt off and guards itself by origin.
 */
(function () {
  "use strict";

  var ENDPOINT = "https://ncdmhmgkurfphdrjvhin.supabase.co/functions/v1/sender-sync";

  function say(box, msg, state) {
    var el = box.querySelector(".ebf-sub__say");
    if (!el) return;
    el.textContent = msg;
    if (state) { el.setAttribute("data-state", state); }
    else { el.removeAttribute("data-state"); }
  }

  function wire(box) {
    var form = box.querySelector("form");
    if (!form || form.getAttribute("data-wired")) return;
    form.setAttribute("data-wired", "1");

    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var input = form.querySelector("input[type=email]");
      var btn = form.querySelector("button[type=submit]");
      var email = ((input && input.value) || "").trim().toLowerCase();

      if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email)) {
        say(box, "That does not look like an email address.", "err");
        if (input) input.focus();
        return;
      }

      if (btn) btn.disabled = true;
      say(box, "One moment…", null);

      /* Which page it came from, so it is possible to see later which pages
         actually persuade somebody -- a department hub, a deal page, a guide.
         Without it every sign-up looks the same and there is nothing to learn
         from. Trimmed, because the column is 80 characters. */
      var from = ("site" + location.pathname).slice(0, 80);

      fetch(ENDPOINT, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email: email,
          source: from,
          consent_source: "sign-up form at " + location.pathname
        })
      }).then(function (r) {
        return r.json().catch(function () { return null; });
      }).then(function (out) {
        if (out && out.ok) {
          say(box, out.already
            ? "You are already on the list — nothing more to do."
            : "Done. The next weekly email will come to you.", "ok");
          if (input) input.value = "";
        } else {
          say(box, "That did not save. Please try again in a moment.", "err");
        }
      }).catch(function () {
        say(box, "That did not save. Please try again in a moment.", "err");
      }).then(function () {
        if (btn) btn.disabled = false;
      });
    });
  }

  function init() {
    var boxes = document.querySelectorAll(".ebf-sub");
    for (var i = 0; i < boxes.length; i++) { wire(boxes[i]); }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
