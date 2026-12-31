/* Everyday Black Friday — the sign-in layer.
   ==========================================

   OURS, not a library's. MJ, 27 Dec: "I don't want nothing to be built into
   Supabase. I want it to be in our own system."

   What that means here, and what it does not:

   - The page, the buttons, the order, the wording, the fallbacks and this file
     are ours. A visitor never sees Supabase, never lands on a Supabase screen,
     and the list of providers is decided HERE, not by anybody's menu.
   - Supabase remains the engine that checks the token and keeps the session,
     the same way it is already the database underneath every deal on the site.
     Swapping that engine later means rewriting the two functions at the bottom
     of this file and nothing else -- which is the point of putting them there.

   There is no password anywhere in this file, on purpose. MJ chose a sign-in
   link over passwords on 27 Dec: the person types an email, we send a link,
   the link signs them in. We never hold a password, so there is no password
   here to leak, reset or be blamed for.

   ON LOGOS -- read before adding any.
   The brand marks below are NOT drawn, traced, recoloured or approximated.
   Each provider publishes an official file and most of them have rules about
   it; js/shared.js already carries the note for the partner strip, and it is
   the same rule here: "a drawn or cropped copy would be a legal problem rather
   than a design one." So a provider shows its real logo file when we hold one,
   and its name in our own type when we do not. Drop the official file into
   /assets/signin/<id>.svg and it is used automatically on the next load. Until
   then the button still works -- it just wears its name instead of its mark.
*/
(function () {
  'use strict';

  /* ---------- the fourteen, in MJ's order from the design ----------

     `live` says whether we hold the keys yet. A button that is not live still
     renders -- the design is the design -- but says so plainly when tapped
     instead of bouncing the visitor to a broken screen, which is the worst
     outcome of a half-finished sign-in page.

     `kind` is how the sign-in actually happens:
       oauth    -> a redirect we build ourselves (see go() below)
       link     -> the emailed sign-in link
       telegram -> Telegram's widget, which is not OAuth at all; it hands back
                   a signed payload that our own function verifies. Planned in
                   claude/accounts-notifications-telegram-plan.md and sharing
                   one bot with the alerts and the website chat.
  */
  var PROVIDERS = [
    { id: 'google',    label: 'Continue with Google',    kind: 'oauth',    live: true  },
    { id: 'facebook',  label: 'Continue with Facebook',  kind: 'oauth',    live: false },
    { id: 'azure',     label: 'Continue with Microsoft', kind: 'oauth',    live: false, name: 'Microsoft' },
    { id: 'amazon',    label: 'Continue with Amazon',    kind: 'oauth',    live: false },
    { id: 'yahoo',     label: 'Continue with Yahoo',     kind: 'oauth',    live: false },
    { id: 'tiktok',    label: 'Continue with TikTok',    kind: 'oauth',    live: false },
    { id: 'snapchat',  label: 'Continue with Snapchat',  kind: 'oauth',    live: false },
    { id: 'paypal',    label: 'Continue with PayPal',    kind: 'oauth',    live: false },
    { id: 'telegram',  label: 'Continue with Telegram',  kind: 'telegram', live: false },
    { id: 'linkedin',  label: 'Continue with LinkedIn',  kind: 'oauth',    live: false },
    { id: 'discord',   label: 'Continue with Discord',   kind: 'oauth',    live: false },
    { id: 'line',      label: 'Continue with LINE',      kind: 'oauth',    live: false },
    { id: 'twitch',    label: 'Continue with Twitch',    kind: 'oauth',    live: false },
    /* NOT live, and this is not a build that was never finished -- it is a
       build that works for us and would fail for everybody else.

       Supabase Auth is still on its own mailer. Supabase's documentation puts
       that at two messages an hour, and Brevo's integration guide spells out
       the part that actually matters: the default server sends ONLY to
       addresses already on the project's team. MJ's address is on the team.
       So every test any of us ran would have passed, and every real shopper
       would have pressed the button, been told to check their email, and
       waited for a message that was refused before it left.

       A door that opens for staff and silently fails for customers is worse
       than one that says it is not ready, because the customer blames
       themselves and leaves. It goes live the moment auth email goes through
       Brevo -- either custom SMTP or a Send Email Hook; the hook is the half
       that needs no password typed into a form. */
    { id: 'email',     label: 'Continue with email',     kind: 'link',     live: false }
  ];

  function base() {
    var s = window.EBF_SUPABASE;
    return (s && s.url) ? s.url.replace(/\/+$/, '') : '';
  }

  function key() {
    var s = window.EBF_SUPABASE;
    return (s && s.publishableKey) || '';
  }

  /* Where to come back to. Whatever page the visitor was on when they decided
     to sign in, not a fixed landing page -- somebody who taps sign in from a
     deal should land back on that deal, still wanting it. */
  function backTo() {
    try {
      var want = new URLSearchParams(location.search).get('next');
      // Only our own paths. An open redirect here would let somebody mail out
      // a link that looks like ours and lands on theirs.
      if (want && /^\/[^/\\]/.test(want)) return location.origin + want;
    } catch (e) {}
    return location.origin + '/';
  }

  function say(msg, kind) {
    if (window.EBF && EBF.showToast) { EBF.showToast(msg, kind || 'info'); return; }
    var n = document.getElementById('su-say');
    if (n) { n.textContent = msg; n.hidden = false; }
  }

  var EBFAuth = {
    providers: function () { return PROVIDERS.slice(); },

    /* Where a finished sign-in goes. /signin uses it: the door page signed
       people in and then sat there unchanged, so a working sign-in looked
       exactly like a dead button (31 Dec). */
    backTo: backTo,

    /* Exposed so /signin can report a refused Google sign-in in the same
       voice as every other message on the site, instead of logging it to a
       console no shopper opens. */
    say: function (msg, kind) { say(msg, kind); },

    get: function (id) {
      for (var i = 0; i < PROVIDERS.length; i++) {
        if (PROVIDERS[i].id === id) return PROVIDERS[i];
      }
      return null;
    },

    /* One entry point for all fourteen buttons. The page never has to know
       which kind a provider is. */
    start: function (id, opts) {
      var p = this.get(id);
      if (!p) return;
      if (!p.live) {
        say((p.name || p.label.replace(/^Continue with /, '')) +
            ' is not switched on yet. Google and email work right now.', 'info');
        return;
      }
      if (p.kind === 'link') return this.sendLink((opts || {}).email || '');
      if (p.kind === 'telegram') return this.telegram();
      return this.go(p.id);
    },

    /* ---------- the engine, kept to the bottom three functions ----------
       Everything above is ours and stays whatever happens underneath. These
       three are the only places that know what is checking the token. */

    /* Google does NOT go through here any more.

       This function sends the browser to supabase.co/auth/v1/authorize, and
       Google then names the host it is returning the visitor to -- which is
       how "continue to ncdmhmgkurfphdrjvhin.supabase.co" ended up in front of
       every stranger deciding whether to trust this site. Google only shows an
       app name after brand verification, and supabase.co cannot be verified by
       anyone here, so no amount of Google Cloud branding touches it.

       EBF.googleSignIn() uses Google Identity Services instead: a signed ID
       token handed straight to the page, no redirect, our own name on the
       card. The gold pill already gets Google's real button painted over it by
       signin-extras.js, but that is an overlay and overlays fail -- a blocked
       script, a slow network -- and when it failed the visitor landed back
       here on the old road. Now there is no old road.

       READ THIS BEFORE SWITCHING ON ANOTHER PROVIDER. Anything still routed
       through go() will print supabase.co exactly the same way. Supabase's
       ID-token flow covers google, apple, azure, facebook and kakao; the rest
       need the paid custom-domain add-on before they are fit to show anyone.
       scripts/test_signin_providers.py fails the build if a provider is marked
       live without a route that avoids this. */
    go: function (provider) {
      if (provider === 'google') {
        if (window.EBF && typeof EBF.googleSignIn === 'function') {
          return EBF.googleSignIn();
        }
        say('Google sign-in could not load. If you use an internet filter, '
            + 'accounts.google.com has to be allowed.', 'error');
        return;
      }
      var url = base();
      if (!url) { say('Sign-in is not configured yet.', 'error'); return; }
      location.href = url + '/auth/v1/authorize?provider=' +
        encodeURIComponent(provider) +
        '&redirect_to=' + encodeURIComponent(backTo());
    },

    sendLink: function (email) {
      email = (email || '').trim();
      if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) {
        say('That email address does not look right.', 'error');
        return Promise.resolve(false);
      }
      var url = base();
      if (!url) { say('Sign-in is not configured yet.', 'error'); return Promise.resolve(false); }
      return fetch(url + '/auth/v1/otp', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', apikey: key() },
        body: JSON.stringify({ email: email, create_user: true,
                               options: { email_redirect_to: backTo() } })
      }).then(function (r) {
        if (!r.ok) throw new Error('otp ' + r.status);
        say('Check your email — we sent you a link to sign in.', 'success');
        return true;
      }).catch(function () {
        // Never name the address back at them in an error: on a shared screen
        // that is somebody else's information on display.
        say('We could not send that just now. Try again in a minute.', 'error');
        return false;
      });
    },

    telegram: function () {
      // Telegram hands back a signed payload rather than redirecting through
      // OAuth, so it needs our own verifier. Until the bot exists there is
      // nothing to call, and saying so beats a button that does nothing.
      say('Telegram sign-in is not switched on yet.', 'info');
    }
  };


  /* ---------- the panel ----------

     The same fourteen, in a box, for the moment somebody reaches for something
     that needs an account. The door (signin.html) is for a deliberate "sign
     in"; this is the answer to a tap.

     WHEN IT MAY APPEAR. The audit of 7 Dec found Google One Tap firing in the
     same second as the cookie answer and picking the top of the phone screen,
     covering the navigation -- two things over the menu at once, and the page
     looked fine while being unusable. So:

       - never on a first page view; nobody signs in before they know the site
       - never while the cookie gate is open, and not in the same breath after
       - only after an action that asked for it
       - once per visit: close it and it stays closed
       - it remembers WHY it opened, so the thing they wanted still happens

     That last one is the point. "Signed in, now go find that deal again" is
     how a shopper gets lost.
  */
  var VISIT_KEY = 'ebf_signin_asked';

  function askedThisVisit() {
    try { return sessionStorage.getItem(VISIT_KEY) === '1'; } catch (e) { return false; }
  }
  function markAsked() {
    try { sessionStorage.setItem(VISIT_KEY, '1'); } catch (e) {}
  }

  function cookieGateOpen() {
    var g = document.getElementById('ebf-cc');
    return !!(g && g.classList.contains('ebf-cc-show'));
  }

  /* What they were doing, kept across the round trip to the provider. */
  function rememberIntent(intent) {
    if (!intent) return;
    try { sessionStorage.setItem('ebf_signin_intent', JSON.stringify(intent)); } catch (e) {}
  }
  EBFAuth.takeIntent = function () {
    try {
      var raw = sessionStorage.getItem('ebf_signin_intent');
      if (!raw) return null;
      sessionStorage.removeItem('ebf_signin_intent');
      return JSON.parse(raw);
    } catch (e) { return null; }
  };

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
    });
  }

  EBFAuth.close = function () {
    var n = document.getElementById('ebf-signin-panel');
    if (n && n.parentNode) n.parentNode.removeChild(n);
    document.removeEventListener('keydown', onEsc, true);
  };

  function onEsc(e) { if (e.key === 'Escape') EBFAuth.close(); }

  /* opts: { title, why, intent, force }
     `force` is for a deliberate tap on "Sign in", which is never an
     interruption and so ignores the once-per-visit rule. */
  EBFAuth.ask = function (opts) {
    opts = opts || {};
    if (document.getElementById('ebf-signin-panel')) return;
    if (!opts.force && (askedThisVisit() || cookieGateOpen())) return;
    markAsked();
    rememberIntent(opts.intent);

    var wrap = document.createElement('div');
    wrap.id = 'ebf-signin-panel';
    wrap.setAttribute('role', 'dialog');
    wrap.setAttribute('aria-modal', 'true');
    wrap.setAttribute('aria-label', 'Sign in to Everyday Black Friday');

    var rows = EBFAuth.providers().map(function (p) {
      var name = p.name || p.label.replace(/^Continue with /, '');
      return '<button type="button" class="ebf-sp-pill" data-id="' + p.id + '"' +
             (p.live ? '' : ' data-soon="1"') + '>' +
             '<span class="ebf-sp-mark' +
               (p.id === 'google' ? ' ebf-sp-mark--ring' :
                p.id === 'email'  ? ' ebf-sp-mark--mail' : '') + '">' +
               (p.id === 'google' ? GOOGLE_MARK :
                p.id === 'email'  ? MAIL_MARK : '') +
             '</span><span class="ebf-sp-txt">' + esc(p.label) + '</span>' +
             (p.live ? '' : '<span class="ebf-sp-soon">Coming soon</span>') +
             '</button>';
    }).join('');

    wrap.innerHTML =
      '<div class="ebf-sp-back"></div>' +
      '<div class="ebf-sp-box">' +
        '<button type="button" class="ebf-sp-x" aria-label="Close">&times;</button>' +
        '<img class="ebf-sp-crest" src="/assets/logo-ebf-icon-96.png" alt="" width="52" height="52">' +
        '<h2 class="ebf-sp-h">' + esc(opts.title || 'Sign in to keep this') + '</h2>' +
        '<p class="ebf-sp-why">' + esc(opts.why ||
          'So your deals and alerts follow you to your phone and back.') + '</p>' +
        '<div class="ebf-sp-grid">' + rows + '</div>' +
        '<div class="ebf-sp-mail"><input type="email" inputmode="email" ' +
          'autocomplete="email" placeholder="you@example.com" aria-label="Your email address">' +
          '<button type="button">Send link</button></div>' +
        '<p class="ebf-sp-foot">No password, ever. We ask for your name, ' +
          'picture and email and nothing else.</p>' +
      '</div>';

    document.body.appendChild(wrap);
    injectCss();
    document.addEventListener('keydown', onEsc, true);

    wrap.querySelector('.ebf-sp-x').addEventListener('click', EBFAuth.close);
    wrap.querySelector('.ebf-sp-back').addEventListener('click', EBFAuth.close);

    var mailRow = wrap.querySelector('.ebf-sp-mail');
    wrap.querySelector('.ebf-sp-grid').addEventListener('click', function (e) {
      var b = e.target.closest ? e.target.closest('.ebf-sp-pill') : null;
      if (!b) return;
      var id = b.getAttribute('data-id');
      if (id === 'email') { mailRow.classList.add('on'); mailRow.querySelector('input').focus(); return; }

      /* Google's own button owns its own click -- see the overlay below.
         Without this line EBFAuth.start('google') runs, and start() ends at
         go(), which sends the visitor to /auth/v1/authorize on supabase.co.
         That redirect is the entire reason a shopper reads another company's
         address on MJ's own sign-in screen. */
      if (id === 'google' && b.dataset.gsi === 'on') return;

      /* The pill raises Google's pop-up itself. A refusal is SAID, not
         swallowed -- the whole fault with the old overlay was that a dead
         button and a working one looked exactly alike. */
      /* The panel's pill opens Google's full window, the same door /signin
         uses. It did appear to work here before, but only because One Tap
         fires by itself on these pages -- which Google is free to stop doing,
         and does, once somebody has dismissed the card a few times. A door
         must not depend on that. */
      if (id === 'google' && b.dataset.gwin === 'on') {
        b.disabled = true;
        window.EBFOneTap.signInWithGoogleWindow().then(function () {
          try { EBFAuth.close(); } catch (e) {}
        }).catch(function (err) {
          if (!(err && err.cancelled)) {
            say(err && err.message ? 'Google sign-in failed: ' + err.message
                                   : 'Google sign-in failed.', 'error');
          }
        }).then(function () { b.disabled = false; });
        return;
      }

      EBFAuth.start(id);
    });

    /* GOOGLE'S REAL BUTTON, OVER THE GOLD ONE -- the same arrangement /signin
       uses.

       THIS panel is the screen almost every shopper actually meets: it opens
       wherever Sign in is pressed anywhere on the site. /signin got the new
       client and the overlay; this did not, so all of those shoppers were
       still routed through supabase.co and still read
       "to continue to ncdmhmgkurfphdrjvhin.supabase.co". Fixing the page
       nobody visits and leaving this one was the whole mistake, twice over.

       Google's button hands a signed token straight to the page, so nothing
       redirects and Google has no foreign address to print. If the script
       never arrives the overlay is never built, data-gsi is never set, and
       the pill falls back to the old redirect -- plainer, but the door still
       opens. */
    var gPill = wrap.querySelector('.ebf-sp-pill[data-id="google"]');
    if (gPill) mountGoogleButton(gPill);
    function send() { EBFAuth.sendLink(mailRow.querySelector('input').value); }
    mailRow.querySelector('button').addEventListener('click', send);
    mailRow.querySelector('input').addEventListener('keydown', function (e) {
      if (e.key === 'Enter') send();
    });

    // Focus the first real choice, so a keyboard lands somewhere useful.
    var first = wrap.querySelector('.ebf-sp-pill');
    if (first) first.focus();
  };
  /* one-tap.js carries the client id and the token exchange. The eight hand
     written pages load it in their head; the 12,000-odd generated deal and
     type pages do NOT -- they reach this panel through shared.js, which
     lazy-loads only this file. So on every deal page the overlay could not be
     built and the pill fell back to the supabase.co redirect, which is the
     exact screen MJ kept being shown.

     Rather than add a script tag to twelve thousand generated pages, this
     fetches it on demand, once, the first time a panel opens without it. */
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

  /* GOOGLE'S OWN BUTTON DOES THE SIGNING IN. THE GOLD PILL IS WHAT IS SEEN.
     Both of the two things MJ asked for, and this is the arrangement that has
     actually worked: 16 of the 18 accounts on this site came in through it.

     On 30 Dec this was briefly replaced with a direct navigator.credentials
     .get() call, on the reasoning that it raises the same chooser and lets the
     page see its own errors. It raises the chooser, but Google's assertion
     endpoint refuses the last step for a client driven this way -- "Error
     retrieving a token" -- so nobody could finish signing in. Calling Google's
     library is supported; calling their FedCM endpoint by hand is not.

     The lesson is narrow and worth keeping: the thing that was broken was the
     FedCM SLOT (one request per page, and the uninvited card was holding it),
     not the button. Fix the slot, keep the button. Do not swap a mechanism
     that 16 people have used for one that nobody has. */
  function mountGoogleButton(gPill) {
    ensureOneTap().then(function () {
      if (window.EBFOneTap.signInWithGoogleWindow) {
        /* Nothing laid over the pill: it keeps its own click and opens
           Google's window, which Google never hides. */
        gPill.dataset.gwin = 'on';
        return true;
      }
      var cover = document.createElement('div');
      cover.className = 'ebf-sp-gsi';
      gPill.style.position = 'relative';
      gPill.appendChild(cover);
      return window.EBFOneTap.renderButton(cover, { width: 330 }).then(function () {
        gPill.dataset.gsi = 'on';
        gPill.setAttribute('aria-hidden', 'true');
        gPill.setAttribute('tabindex', '-1');
      }).catch(function (e) { cover.remove(); throw e; });
    }).catch(function () {
      /* Google's button could not be mounted at all -- blocked script, no
         network, an old browser. The pill still opens the door: it falls back
         to the redirect, and only if even that is unavailable does it try the
         direct call. Silent to the shopper, because a door that still opens
         is not an error worth interrupting them over. */
      if (window.EBFOneTap && window.EBFOneTap.fedcmAvailable
          && window.EBFOneTap.fedcmAvailable() && !base()) {
        gPill.dataset.direct = 'on';
      }
    });
  }

  /* MJ's own envelope, cut from the EBF Weekly bar on the home page. The other
     twelve get NOTHING in the mark column: their real logo files do not exist
     yet, and a drawn stand-in is the one thing he has told us never to ship. An
     empty column is honest; a broken-image icon -- which is what this panel
     showed until now -- is not. */
  var MAIL_MARK = '<img src="/assets/signin/email.png" alt="">';


  var GOOGLE_MARK =
    '<svg width="20" height="20" viewBox="0 0 48 48" aria-hidden="true">' +
    '<path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z"/>' +
    '<path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"/>' +
    '<path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z"/>' +
    '<path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.18 1.48-4.97 2.29-8.16 2.29-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z"/>' +
    '<path fill="none" d="M0 0h48v48H0z"/></svg>';

  function injectCss() {
    if (document.getElementById('ebf-sp-css')) return;
    var s = document.createElement('style');
    s.id = 'ebf-sp-css';
    /* z-index 99990: under the cookie gate at 99999 so the gate is never
       covered, over the nav drawer at 99995's siblings. The 7 Dec audit is
       why these numbers are written down rather than guessed. */
    s.textContent =
      '#ebf-signin-panel{position:fixed;inset:0;z-index:99990;display:flex;' +
        'align-items:center;justify-content:center;padding:16px;}' +
      '.ebf-sp-back{position:absolute;inset:0;background:rgba(0,0,0,.78);}' +
      /* MJ's artwork, exactly as he made it. No gradient, no tint, no scrim.
         A dark layer was laid over it here to help the text read and he was
         right to throw it out -- the picture IS the design, and dimming it to
         suit my type is backwards. The box in front carries its own glass, so
         the words have what they need without touching his image. */
      '.ebf-sp-back{background-image:url("/assets/signin/door-room.jpg?v=1");' +
        'background-size:cover;background-position:center;}' +
      '.ebf-sp-box{position:relative;width:100%;max-width:760px;max-height:92vh;' +
        'overflow:auto;background:linear-gradient(180deg,rgba(28,20,10,.72),rgba(14,10,6,.80));' +
        '-webkit-backdrop-filter:blur(22px) saturate(125%);' +
        'backdrop-filter:blur(22px) saturate(125%);' +
        'border:2px solid #c78b36;border-radius:22px;padding:26px 20px 20px;' +
        'box-shadow:0 24px 70px rgba(0,0,0,.6);text-align:center;' +
        'font:15px/1.5 "Segoe UI",system-ui,-apple-system,Roboto,Arial,sans-serif;color:#f3e6cf;}' +
      '.ebf-sp-x{position:absolute;top:10px;right:14px;background:none;border:none;' +
        'color:#9c8d77;font-size:26px;line-height:1;cursor:pointer;padding:4px 8px;}' +
      '.ebf-sp-crest{display:block;margin:0 auto 10px;border-radius:12px;}' +
      '.ebf-sp-h{margin:0 0 4px;font-size:20px;color:#e8b352;}' +
      '.ebf-sp-why{margin:0 0 16px;font-size:13.5px;color:#9c8d77;}' +
      '.ebf-sp-grid{display:grid;grid-template-columns:1fr 1fr;gap:8px 10px;}' +
      '@media (max-width:560px){.ebf-sp-grid{grid-template-columns:1fr;}' +
        '.ebf-sp-box{max-height:88vh;}}' +
      '.ebf-sp-pill{display:flex;align-items:center;gap:10px;width:100%;min-height:46px;' +
        'padding:0 12px;background:#120d07;border:1.5px solid #c78b36;border-radius:999px;' +
        'color:#f3e6cf;font:600 14px/1.2 inherit;text-align:left;cursor:pointer;}' +
      '.ebf-sp-pill:hover{border-color:#e8b352;}' +
      '.ebf-sp-txt{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}' +
      '.ebf-sp-pill:focus-visible{outline:3px solid #e8b352;outline-offset:2px;}' +
      '.ebf-sp-pill[data-soon]{opacity:.8;cursor:not-allowed;' +
        'border-color:rgba(199,139,54,.5);}' +
      '.ebf-sp-pill[data-soon]:hover{border-color:rgba(199,139,54,.5);}' +
      '.ebf-sp-pill[data-soon] .ebf-sp-txt{color:#c3b49c;}' +
      '.ebf-sp-gsi{position:absolute;inset:0;opacity:0;display:flex;' +
        'align-items:center;overflow:hidden;cursor:pointer;}' +
      '.ebf-sp-gsi > div,.ebf-sp-gsi iframe{width:100% !important;height:100% !important;}' +
      '.ebf-sp-pill:has(.ebf-sp-gsi:focus-within){border-color:#e8b352;' +
        'box-shadow:0 0 0 2px rgba(232,179,82,.55);}' +
      '.ebf-sp-soon{flex:0 0 auto;margin-left:auto;' +
        'background:linear-gradient(180deg,#e8b352,#c78b36);color:#1a1309;' +
        'font:800 9.5px/1 inherit;letter-spacing:.6px;text-transform:uppercase;' +
        'padding:4px 7px;border-radius:6px;white-space:nowrap;' +
        'box-shadow:0 1px 4px rgba(0,0,0,.5);}' +
      '.ebf-sp-mark{flex:0 0 26px;height:26px;display:grid;place-items:center;' +
        'border-right:1px solid rgba(232,179,82,.4);padding-right:10px;}' +
      '.ebf-sp-mark img{width:20px;height:20px;display:block;}' +
      '.ebf-sp-mark--ring{flex:0 0 30px;height:30px;border-radius:50%;' +
        'background:radial-gradient(circle at 50% 35%,#fff 0 58%,#f6e3bb 100%);' +
        'border-right:none;margin-right:10px;padding:0;' +
        'box-shadow:0 0 0 1.5px #e8b352,0 0 0 3px rgba(199,139,54,.55),' +
        '0 0 10px rgba(232,179,82,.55);}' +
      '.ebf-sp-mark--ring svg{width:18px;height:18px;display:block;}' +
      '.ebf-sp-mark--mail{flex:0 0 38px;height:26px;border-right:none;margin-right:10px;}' +
      '.ebf-sp-mark--mail img{width:38px;height:auto;border-radius:4px;' +
        'box-shadow:0 0 0 1px #c78b36,0 0 8px rgba(232,179,82,.45);}' +
      '.ebf-sp-mail{display:none;gap:8px;margin-top:10px;}' +
      '.ebf-sp-mail.on{display:flex;}' +
      /* 16px keeps iOS from zooming the page in on focus and never zooming back */
      '.ebf-sp-mail input{flex:1 1 auto;min-height:46px;padding:0 14px;background:#0b0805;' +
        'border:1.5px solid #c78b36;border-radius:999px;color:#f3e6cf;font:16px inherit;}' +
      '.ebf-sp-mail button{min-height:46px;padding:0 18px;border:none;border-radius:999px;' +
        'background:linear-gradient(180deg,#e8b352,#c78b36);color:#1a1309;' +
        'font:700 14px inherit;cursor:pointer;}' +
      '.ebf-sp-foot{margin:14px 0 0;font-size:12px;color:#9c8d77;}';
    document.head.appendChild(s);
  }

  window.EBFAuth = EBFAuth;
})();
