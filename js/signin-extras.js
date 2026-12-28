/* Everyday Black Friday — two small things around signing in.
 *
 * 1. THE WELCOME. A small card that appears once, just after someone signs
 *    in, greets them by name and fades on its own. No close button: it is a
 *    greeting, not a decision, so making someone dismiss it would be rude.
 *    It is NOT the original-work notice, which is a separate card with
 *    buttons and lives in tracemark-notice.js.
 *
 *    It needs no hook in the sign-in code. It remembers which account it last
 *    welcomed; when the signed-in account differs from that, the sign-in just
 *    happened. Signing out clears it, so signing back in is welcomed again.
 *
 * 2. THE GOLD FRAME around the Google button, so it looks like ours instead
 *    of a stock widget. Two places:
 *      - our own "Continue with Google" button in the sign-in box, which we
 *        can always style;
 *      - Google's One Tap prompt, which we often CANNOT. Modern Chrome draws
 *        that prompt as part of the browser itself (FedCM), and a page cannot
 *        reach inside browser chrome. Where Google still renders it as an
 *        element on the page, the frame is applied; where it does not, this
 *        does nothing and breaks nothing. That is a browser limit, not a bug.
 */
(function () {

  /* ================= 1. The welcome ================= */

  var LAST = 'ebf_welcome_last';
  var SHOW_MS = 5200;

  function user() {
    try { return (window.EBF && window.EBF.getUser) ? window.EBF.getUser() : null; }
    catch (e) { return null; }
  }

  /* A first name if we have one, and nothing invented if we do not. */
  function firstName(u) {
    try {
      var raw = (u.user_metadata && (u.user_metadata.full_name || u.user_metadata.name))
                || u.name || '';
      if (!raw && u.email) raw = String(u.email).split('@')[0].replace(/[._+-].*$/, '');
      raw = String(raw).trim().split(/\s+/)[0];
      if (!raw || raw.length > 20) return '';
      if (!/^[A-Za-z'À-ɏ-]+$/.test(raw)) return '';
      return raw.charAt(0).toUpperCase() + raw.slice(1);
    } catch (e) { return ''; }
  }

  var WCSS = [
    '#ebf-wel{position:fixed;right:20px;bottom:20px;z-index:99992;max-width:312px;',
      'opacity:0;transform:translateY(12px);transition:opacity .4s ease,transform .4s ease;',
      'font-family:"DM Sans",system-ui,-apple-system,sans-serif;pointer-events:none;}',
    '#ebf-wel.ebf-wel-show{opacity:1;transform:translateY(0);}',
    '.ebf-wel-card{position:relative;border-radius:15px;padding:15px 18px;',
      'border:1px solid rgba(213,160,71,.32);',
      'box-shadow:0 18px 44px rgba(0,0,0,.5),inset 0 1px rgba(255,255,255,.05);',
      'background:radial-gradient(ellipse 130% 100% at 100% 0%,rgba(158,105,34,.3),transparent 62%),#241f1b;',
      'display:flex;align-items:center;gap:12px;}',
    '.ebf-wel-card:before{content:"";position:absolute;left:16px;right:16px;top:0;height:1px;',
      'background:linear-gradient(90deg,transparent,rgba(244,209,139,.6),transparent);}',
    '.ebf-wel-logo{height:30px;width:auto;flex:0 0 auto;',
      'filter:drop-shadow(0 0 8px rgba(237,170,64,.35));}',
    '.ebf-wel-h{font-family:"Playfair Display",Georgia,serif;font-size:16px;font-weight:700;',
      'color:#f4d18b;margin:0 0 2px;line-height:1.2;}',
    '.ebf-wel-p{font-size:12.5px;line-height:1.45;color:#c9bfb1;margin:0;}',
    '@media(max-width:560px){#ebf-wel{left:12px;right:12px;bottom:12px;max-width:none;}}',
    '@media(prefers-reduced-motion:reduce){#ebf-wel{transition:none;}}'
  ].join('');

  function showWelcome(name) {
    if (document.getElementById('ebf-wel')) return;

    var style = document.createElement('style');
    style.textContent = WCSS;
    document.head.appendChild(style);

    var head = name ? ('Welcome back, ' + name + '.') : 'You’re signed in.';

    var wrap = document.createElement('div');
    wrap.id = 'ebf-wel';
    wrap.setAttribute('role', 'status');
    wrap.setAttribute('aria-live', 'polite');
    wrap.innerHTML =
      '<div class="ebf-wel-card">' +
        '<img class="ebf-wel-logo" src="/assets/logo-ebf-128.png" alt="" width="128" height="128">' +
        '<div>' +
          '<p class="ebf-wel-h">' + head + '</p>' +
          '<p class="ebf-wel-p">Your alerts and saved deals follow you here.</p>' +
        '</div>' +
      '</div>';
    document.body.appendChild(wrap);

    requestAnimationFrame(function () { wrap.classList.add('ebf-wel-show'); });

    // Fades itself. No button to press.
    setTimeout(function () {
      wrap.classList.remove('ebf-wel-show');
      setTimeout(function () {
        if (wrap && wrap.parentNode) wrap.parentNode.removeChild(wrap);
      }, 500);
    }, SHOW_MS);
  }

  function checkWelcome() {
    var u = user();
    var seenId = '';
    try { seenId = localStorage.getItem(LAST) || ''; } catch (e) {}

    if (!u || !u.id) {
      // Signed out: forget, so the next sign-in is welcomed again.
      if (seenId) { try { localStorage.removeItem(LAST); } catch (e) {} }
      return;
    }
    if (String(u.id) === seenId) return;        // already welcomed this account
    try { localStorage.setItem(LAST, String(u.id)); } catch (e) {}
    setTimeout(function () { showWelcome(firstName(u)); }, 700);
  }

  /* ================= 2. The gold frame ================= */

  var FCSS = [
    /* A ring drawn OUTSIDE the button with box-shadow, so the button keeps
       its exact size and position. The first version wrapped the button in a
       padded element, which made it bigger than the space the page had left
       for it and clipped the top off inside the sign-in box. A shadow cannot
       do that: it takes no layout room at all. */
    '.ebf-gcover{position:absolute;inset:0;opacity:0;overflow:hidden;',
      'display:flex;align-items:center;cursor:pointer;z-index:2;}',
    '.ebf-gcover > div,.ebf-gcover iframe{width:100%!important;height:100%!important;}',
    '.ebf-gframed{border-radius:50px!important;',
      'box-shadow:0 0 0 2px #e6b65a,0 0 0 4px rgba(230,182,90,.22),',
      '0 0 20px rgba(216,169,79,.45)!important;}',
    /* Google One Tap, only where the browser lets a page see it. */
    '#credential_picker_container,#credential_picker_iframe{',
      'border-radius:14px!important;',
      'box-shadow:0 0 0 2px rgba(216,169,79,.85),0 18px 44px rgba(0,0,0,.5)!important;',
      'overflow:hidden!important;}'
  ].join('');

  /* ---- Google's real button, over every gold one on the site ----

     Five pages -- index, categories, hq, saved and search -- carry their own
     sign-in box written straight into the HTML, each with

         <button class="g-btn" onclick="EBF.signIn()">

     and EBF.signIn() does exactly one thing: sets location.href to
     /auth/v1/authorize?provider=google on supabase.co. That redirect is why a
     shopper pressing Continue with Google read

         to continue to ncdmhmgkurfphdrjvhin.supabase.co

     on MJ's own sign-in screen.

     It was fixed three times before this and the screen never changed, because
     every fix was aimed at a different button: first the /signin page, then a
     second handler on that page, then the panel in signin.js. All three were
     real faults, all three were genuinely fixed, and none was the button on
     the home page -- the one almost every shopper actually presses. A new
     OAuth client was built too and could not help either: the client is not
     what puts that name on screen. The redirect is.

     This function already walks every Google button on every page and already
     re-runs on a MutationObserver, so it is the one place that sees all of
     them, boxes built on demand included. Google's own button is mounted
     invisibly on top of each: the gold one is what a shopper sees, Google's is
     what the click lands on, and the token comes straight back to the page
     with nothing redirected and no foreign name to print.

     onclick is stripped once that succeeds, so the redirect cannot fire from
     underneath. If Google's script never arrives, nothing is mounted, onclick
     is untouched, and the old redirect still signs people in -- uglier, but
     working. */

  var oneTapLoading = null;
  function ensureOneTap() {
    if (window.EBFOneTap && window.EBFOneTap.renderButton) return Promise.resolve();
    if (oneTapLoading) return oneTapLoading;
    oneTapLoading = new Promise(function (resolve, reject) {
      var sc = document.createElement('script');
      sc.src = '/js/one-tap.js';
      sc.async = true;
      sc.onload = function () {
        (window.EBFOneTap && window.EBFOneTap.renderButton)
          ? resolve() : reject(new Error('no EBFOneTap'));
      };
      sc.onerror = function () { reject(new Error('one-tap.js did not load')); };
      document.head.appendChild(sc);
    });
    return oneTapLoading;
  }

  function mountRealGoogle(b) {
    if (b.dataset.gsi === 'on' || b.dataset.gsi === 'trying') return;
    b.dataset.gsi = 'trying';
    ensureOneTap().then(function () {
      var cover = document.createElement('span');
      cover.className = 'ebf-gcover';
      if (getComputedStyle(b).position === 'static') b.style.position = 'relative';
      b.appendChild(cover);
      var w = Math.round(b.getBoundingClientRect().width) || 320;
      return window.EBFOneTap.renderButton(cover, { width: Math.min(Math.max(w, 200), 400) })
        .then(function () {
          b.dataset.gsi = 'on';
          b.removeAttribute('onclick');   /* the redirect cannot fire now */
          b.onclick = null;
        })
        .catch(function (e) { cover.remove(); throw e; });
    }).catch(function () {
      b.dataset.gsi = '';                 /* leave the old redirect working */
    });
  }

  function frameGoogleButtons() {
    var btns = document.querySelectorAll('button,a');
    for (var i = 0; i < btns.length; i++) {
      var b = btns[i];
      var txt = (b.textContent || '').trim().toLowerCase();
      if (txt.indexOf('continue with google') === -1 &&
          txt.indexOf('sign in with google') === -1) continue;
      /* Skip the panel's own pill: signin.js mounts Google there itself, and
         two overlays on one button would fight. */
      if (b.classList.contains('ebf-sp-pill')) continue;
      if (!b.classList.contains('ebf-gframed')) b.classList.add('ebf-gframed');
      mountRealGoogle(b);
    }
  }

  function init() {
    var style = document.createElement('style');
    style.textContent = FCSS;
    document.head.appendChild(style);

    frameGoogleButtons();
    checkWelcome();

    /* The sign-in box is built on demand and One Tap arrives late, so watch
       for both instead of running once and hoping. Cheap: it only looks at
       nodes that were actually added. */
    try {
      var mo = new MutationObserver(function () { frameGoogleButtons(); });
      mo.observe(document.body, { childList: true, subtree: true });
      setTimeout(function () { mo.disconnect(); }, 60000);
    } catch (e) { /* old browser: the first pass already ran */ }

    /* A sign-in can finish without a page load, so re-check for a while. */
    var n = 0;
    var t = setInterval(function () {
      checkWelcome();
      if (++n > 40) clearInterval(t);
    }, 1500);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
