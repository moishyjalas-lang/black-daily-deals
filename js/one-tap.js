/* Everyday Black Friday — Google One Tap sign-in.
 *
 * WHAT THIS IS
 * The small "Continue as <name>" box that appears by itself in the corner for
 * a visitor who is already signed in to Google in this browser. One tap and
 * they have an account here, without hunting for a Register button and without
 * leaving the page. The existing "Sign in with Google" button still works and
 * is untouched; this is an extra door, not a replacement.
 *
 * THE RULES IT FOLLOWS (MJ's, set 2 Dec 2026)
 *   - only for someone who is NOT already signed in to this site
 *   - never before the cookie banner has been answered; two pop-ups at once
 *     is how a site loses a visitor in the first three seconds
 *   - if they close it, leave them alone: Chrome's own FedCM embargo stops it
 *     coming straight back, and the cooldown below stops us asking again for
 *     a week even in browsers that have no embargo
 *   - never sign anyone in silently: auto_select is off, so nothing happens
 *     until the person actually taps
 *
 * THE NONCE, WHICH IS THE PART THAT GOES WRONG IN PRODUCTION
 * Google is given the SHA-256 hex of a fresh random nonce and bakes that hash
 * into the signed ID token. Supabase is given the RAW nonce; it hashes what we
 * send and compares the two. Sending the same value to both is what produces
 * the "Nonces mismatch" error, and sending none at all makes Supabase reject
 * the token outright. Without this, a token lifted from another site could be
 * replayed here, so the check is worth getting right rather than switching off
 * with Supabase's "Skip nonce check" toggle.
 *
 * NOTHING SECRET IS IN THIS FILE. A Google OAuth client ID is designed to be
 * public and ships in the page source of every site that uses Google sign-in.
 * The client SECRET lives only in the Supabase dashboard and is never here.
 */
(function () {
  'use strict';

  var CLIENT_ID = '90527749846-vkl33r7pdhq4l64ab8gegsbmk4tn76iv.apps.googleusercontent.com';
  var GSI       = 'https://accounts.google.com/gsi/client';
  var CONSENT   = 'ebf_cookie_consent';   // written by js/cookie-consent.js
  var SESSION   = 'ebf_sb_session';       // written by js/shared.js
  var ASKED     = 'ebf_onetap_asked';     // ours: when we last offered
  var COOLDOWN  = 7 * 24 * 60 * 60 * 1000;
  var WAIT_MS   = 60000;                  // stop waiting for the banner after a minute

  function get(key) {
    try { return localStorage.getItem(key); } catch (e) { return null; }
  }

  /* Someone already signed in to the site must never see this. */
  function signedIn() {
    var raw = get(SESSION);
    if (!raw) return false;
    try { return !!JSON.parse(raw).access_token; } catch (e) { return false; }
  }

  function answeredCookieBanner() {
    return !!get(CONSENT);
  }

  function asRecentlyAsked() {
    var t = Number(get(ASKED) || 0);
    return t > 0 && (Date.now() - t) < COOLDOWN;
  }

  function markAsked() {
    try { localStorage.setItem(ASKED, String(Date.now())); } catch (e) {}
  }

  /* A fresh nonce: the raw value for Supabase, its SHA-256 hex for Google. */
  async function makeNonce() {
    var bytes = new Uint8Array(32);
    crypto.getRandomValues(bytes);
    var raw = btoa(String.fromCharCode.apply(null, bytes));
    var digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(raw));
    var hashed = Array.from(new Uint8Array(digest))
      .map(function (b) { return b.toString(16).padStart(2, '0'); })
      .join('');
    return { raw: raw, hashed: hashed };
  }

  function loadGoogleScript() {
    return new Promise(function (resolve, reject) {
      if (window.google && window.google.accounts && window.google.accounts.id) {
        return resolve();
      }
      var s = document.createElement('script');
      s.src = GSI;
      s.async = true;
      s.defer = true;
      s.onload = function () { resolve(); };
      s.onerror = function () { reject(new Error('Google sign-in script did not load')); };
      document.head.appendChild(s);
    });
  }

  /* Trade Google's signed ID token for a Supabase session.
   * The site has no Supabase library, so this is the plain REST call that
   * supabase-js makes underneath: POST /auth/v1/token?grant_type=id_token.
   */
  async function exchange(credential, rawNonce) {
    var cfg = window.EBF_SUPABASE || {};
    if (!cfg.url || !cfg.publishableKey) throw new Error('Supabase is not configured on this page');
    var res = await fetch(cfg.url + '/auth/v1/token?grant_type=id_token', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', apikey: cfg.publishableKey },
      body: JSON.stringify({ provider: 'google', id_token: credential, nonce: rawNonce })
    });
    var body = await res.json().catch(function () { return {}; });
    if (!res.ok || !body.access_token) {
      throw new Error(body.error_description || body.msg || body.error || 'sign-in was refused');
    }
    return body;
  }

  /* A failed exchange must not look like a success. The session is only
   * written once Supabase has actually handed one back. */
  async function onCredential(response, rawNonce, loud) {
    try {
      var session = await exchange(response.credential, rawNonce);
      var store = {
        access_token: session.access_token,
        refresh_token: session.refresh_token || '',
        at: Date.now()
      };
      try { localStorage.setItem(SESSION, JSON.stringify(store)); } catch (e) {}

      var user = null;
      if (window.EBF && typeof window.EBF.loadSbUser === 'function') {
        user = await window.EBF.loadSbUser();
      }
      var name = (user && user.name ? String(user.name).split(' ')[0] : '') ||
                 (session.user && session.user.user_metadata && session.user.user_metadata.name
                   ? String(session.user.user_metadata.name).split(' ')[0] : '');
      /* No toast here. showToast('success') paints a bright green box, which
         is not our palette and looked like a different site's widget. The
         welcome is now the gold card in signin-extras.js, which greets by
         name and fades on its own. `name` is still read above because the
         signed-in event below is what the rest of the page listens to. */
      void name;
      // Let the rest of the page react exactly as it does after the redirect.
      document.dispatchEvent(new CustomEvent('ebf:signed-in', { detail: { via: 'one-tap' } }));
    } catch (err) {
      // Quiet on purpose for the UNINVITED card: the visitor did not ask for
      // that box, so a red error over a page they are reading would be worse
      // than nothing. The ordinary Sign in button is still there.
      //
      // Loud when somebody PRESSED a button. They are waiting for an answer,
      // and silence there is the exact fault that left the gold pill looking
      // dead for days. The caller shows the message.
      if (window.console) console.warn('[one-tap] ' + err.message);
      if (loud) throw err;
    }
  }

  /* ONE INITIALISE PER PAGE, SHARED.
     google.accounts.id.initialize() may be called once. It binds the client id,
     the callback AND the nonce together, so a second call with a second nonce
     silently breaks the first -- the token comes back carrying a hash of a
     nonce we are no longer holding, and Supabase rejects it as a mismatch.

     Two things want Google on the sign-in door: the corner card that appears by
     itself, and the real Google button in the panel. Both go through here, so
     there is one nonce and one callback however many of them run. */
  var initPromise = null;
  function ensureInit() {
    if (initPromise) return initPromise;
    initPromise = (async function () {
      if (!CLIENT_ID || CLIENT_ID.indexOf('.apps.googleusercontent.com') === -1) {
        throw new Error('no client id');
      }
      if (!window.crypto || !crypto.subtle) throw new Error('needs https');
      await loadGoogleScript();
      if (!(window.google && google.accounts && google.accounts.id)) {
        throw new Error('gsi did not arrive');
      }
      var nonce = await makeNonce();
      google.accounts.id.initialize({
        client_id: CLIENT_ID,
        callback: function (r) { onCredential(r, nonce.raw); },
        nonce: nonce.hashed,
        auto_select: false,          // never sign anyone in without a tap
        cancel_on_tap_outside: true,
        context: 'signup',
        itp_support: true
        // use_fedcm_for_prompt is deliberately absent: Google deprecated the
        // flag and ignores it. On Chrome the prompt is the browser's own FedCM
        // chooser.
      });
      return true;
    })();
    return initPromise;
  }

  /* NEVER ON THE SIGN-IN PAGE, AND NOT FOR TIDINESS.
     Chrome allows exactly ONE outstanding navigator.credentials.get() per
     page. google.accounts.id.prompt() opens one and holds it open, even when
     Google decides not to draw the One Tap card -- the request stays live
     with nothing on screen.

     Google's rendered button on the sign-in page needs that same slot. With
     the prompt still holding it, Chrome refuses the button's request with
     "Only one navigator.credentials.get request may be outstanding at one
     time". That refusal never reaches the page: no console error, no network
     call, no UI. The visitor presses Continue with Google and NOTHING
     happens, which is exactly what MJ reported on 30 Dec.

     Measured in his Chrome that night: with the prompt outstanding the
     request was rejected; after google.accounts.id.cancel() the identical
     request was accepted and the chooser opened.

     The sign-in page is already the invitation, so the uninvited card has
     nothing to add there -- and it costs the button. Everywhere else the
     popups stay, as MJ asked. */
  function onSignInPage() {
    return /^\/signin(\.html)?\/?$/.test(location.pathname);
  }

  /* A RENDERED BUTTON OUTRANKS THE UNINVITED CARD.
     The sign-in PANEL -- the one that opens wherever Sign in is pressed, on
     alerts, on a deal page, anywhere -- mounts Google's button through
     renderButton below. renderButton cancels any prompt holding the single
     FedCM slot, but on a phone start() is deliberately delayed 2500 ms, so the
     prompt can fire AFTER the button is mounted and take the slot straight
     back. The visitor then meets a button Google has already switched off: it
     draws with a not-allowed cursor and swallows every press, which is what MJ
     reported on the alerts sign-in.

     A rendered button is a door the visitor is standing at. The card is a
     suggestion. The door wins. */
  var buttonRendered = false;

  async function start() {
    if (onSignInPage()) return;
    if (buttonRendered) return;
    if (signedIn() || asRecentlyAsked()) return;
    try { await ensureInit(); } catch (e) { return; }
    /* Re-checked after the await: ensureInit and the phone delay both give the
       panel time to open and mount its button while this was waiting. */
    if (buttonRendered) return;
    markAsked();
    google.accounts.id.prompt();
    guardAgainstCoveringTheMenu();
  }

  /* Google's OWN button, for the sign-in door.
     MJ asked for the real one rather than a gold pill with Google's logo
     pasted on, and he is right for two reasons beyond looks: Google's branding
     terms expect their button, and -- the part that matters here -- this
     button returns a signed ID token straight to this page. The gold pill went
     to /auth/v1/authorize on supabase.co, which is precisely where his
     visitors were being shown Supabase's name. Same destination, different
     door, and this one has our name on it.

     Not gated by the cooldown or by asRecentlyAsked: that governs the card
     that appears uninvited. Somebody standing on the sign-in page pressing a
     button has invited it. */
  /* MJ'S OWN BUTTON, GOOGLE'S OWN POP-UP.
     What he asked for, in his words: he loves the pop-up that Google puts on
     the screen, AND the thing you press has to be his gold "Continue with
     Google" pill. Both. Not one or the other.

     The old arrangement could only give him one of the two honestly. Google's
     renderButton paints THEIR grey button, so it was rendered invisible on top
     of the gold pill to steal the click. That overlay is what kept dying: the
     press landed inside Google's frame, Google declined to act, and the frame
     swallowed the press so the page could not even tell it had happened. A
     button nobody can see failing is a button nobody can fix.

     navigator.credentials.get() raises the SAME pop-up -- it is Chrome's
     FedCM chooser, the identical screen Google's own button opens -- but the
     page makes the call itself. So the gold pill keeps the click, keeps its
     look, and a refusal comes back here as an error we can show instead of
     silence.

     mediation 'required' means the chooser is always drawn. Nobody is ever
     signed in without seeing it and choosing, which is MJ's standing rule.

     Supabase still gets the raw nonce and Google still gets the hash, exactly
     as the header of this file explains -- that part is unchanged, and it is
     the part that breaks in production when it is got wrong. */
  function fedcmAvailable() {
    return typeof window !== 'undefined' &&
           'IdentityCredential' in window &&
           !!(navigator.credentials && navigator.credentials.get) &&
           !!(window.crypto && crypto.subtle);
  }

  async function signInWithGoogle() {
    if (!fedcmAvailable()) throw new Error('this browser cannot show the Google pop-up');
    /* Any card left open by the uninvited prompt holds the single FedCM slot
       and would make this call fail before Google ever saw it. */
    try {
      if (window.google && google.accounts && google.accounts.id) google.accounts.id.cancel();
    } catch (e) {}

    var nonce = await makeNonce();
    var cred;
    try {
      cred = await navigator.credentials.get({
        identity: {
          providers: [{
            configURL: 'https://accounts.google.com/gsi/fedcm.json',
            clientId: CLIENT_ID,
            nonce: nonce.hashed
          }]
        },
        mediation: 'required'
      });
    } catch (err) {
      /* Closing the chooser is a decision, not a fault, and must not put a red
         error in front of somebody who simply changed their mind. */
      if (err && (err.name === 'AbortError' || err.name === 'NotAllowedError')) {
        var quiet = new Error('cancelled');
        quiet.cancelled = true;
        throw quiet;
      }
      throw err;
    }
    if (!cred || !cred.token) throw new Error('Google did not return a sign-in token');
    await onCredential({ credential: cred.token }, nonce.raw, true);
    return true;
  }

  /* THE CARD, RAISED BY MJ'S OWN BUTTON.
     30 Dec, and this is the thing that was misread for two days. The card a
     visitor sees on the panel pages is NOT the overlay button working -- it is
     start() firing One Tap by itself on page load. On /signin that auto-prompt
     was switched off, so the doors had nothing, and the invisible overlay has
     never signed anybody in anywhere.

     So the pill asks for the card itself. prompt() is a supported call, it is
     the same card, and because a person has just pressed a button there is no
     question of it arriving uninvited.

     It returns what Google decided, so a card that does not appear can be
     SAID rather than leaving another dead-looking button. */
  function promptNow() {
    return new Promise(function (resolve) {
      var settled = false;
      function done(v) { if (!settled) { settled = true; resolve(v); } }
      try { google.accounts.id.cancel(); } catch (e) {}
      try {
        google.accounts.id.prompt(function (n) {
          /* A display moment means the card is up; everything else is Google
             declining, and the reason is worth passing back. */
          if (n.isDisplayMoment && n.isDisplayMoment()) return done({ shown: true });
          if (n.isSkippedMoment && n.isSkippedMoment()) {
            return done({ shown: false, why: (n.getSkippedReason && n.getSkippedReason()) || 'skipped' });
          }
          if (n.isNotDisplayed && n.isNotDisplayed()) {
            return done({ shown: false, why: (n.getNotDisplayedReason && n.getNotDisplayedReason()) || 'not displayed' });
          }
        });
      } catch (e) { return done({ shown: false, why: e.message }); }
      /* Chrome's own chooser reports no moment while it sits waiting, so no
         answer inside three seconds means it is on screen. */
      setTimeout(function () { done({ shown: true, assumed: true }); }, 3000);
    });
  }

  /* GOOGLE'S FULL WINDOW — THE DOOR'S OWN WAY IN.
     MJ, 30 Dec: the card stays on the home page, and the door must work every
     single time regardless.

     It could not, while it asked for the card. Google hides that card on
     purpose once somebody has dismissed it -- two hours, then a day, then
     longer -- so the door was quietly dead for exactly the people who had
     used the site most, MJ first among them. Nothing in our code can overrule
     that, and no amount of retrying changes it.

     Google's full sign-in window is a page, not a suggestion, so Google never
     suppresses it. It comes back to /auth/google.html on OUR domain, which is
     why Google's screen reads blackfridaydealseveryday.com and not the
     Supabase address.

     response_type=id_token asks Google for the signed token directly, so no
     client secret is needed in the browser and nothing has to be swapped
     server-side. prompt=select_account makes Google show the account list
     every time instead of silently reusing one. */
  var POPUP_W = 480, POPUP_H = 640;

  function randomState() {
    var b = new Uint8Array(16);
    crypto.getRandomValues(b);
    return Array.from(b).map(function (x) { return x.toString(16).padStart(2, '0'); }).join('');
  }

  async function signInWithGoogleWindow() {
    if (!(window.crypto && crypto.subtle)) throw new Error('this browser cannot sign in securely');

    /* OPEN THE WINDOW ON THE CLICK ITSELF.
       Browsers only allow window.open while a real press is still being
       handled. Building the nonce first means an await, the press is over by
       the time we ask, and every pop-up blocker refuses -- which would have
       looked exactly like the dead button we have just spent two days on. So
       the window is opened blank immediately and pointed at Google a moment
       later. */
    var y = Math.max(0, (screen.height - POPUP_H) / 2);
    var x = Math.max(0, (screen.width - POPUP_W) / 2);
    var win = window.open('about:blank', 'ebf_google_signin',
      'width=' + POPUP_W + ',height=' + POPUP_H + ',top=' + Math.round(y) + ',left=' + Math.round(x) +
      ',menubar=no,toolbar=no,location=yes,status=no,resizable=yes,scrollbars=yes');
    if (!win) throw new Error('your browser blocked the Google window — allow pop-ups for this site');

    var nonce = await makeNonce();
    /* Kept in this closure and nowhere else. It is checked against what comes
       back below; storage is not involved, because the pop-up does not share
       this tab's sessionStorage after a round trip to Google. */
    var state = randomState();

    var redirect = location.origin + '/auth/google.html';
    var url = 'https://accounts.google.com/o/oauth2/v2/auth' +
      '?client_id=' + encodeURIComponent(CLIENT_ID) +
      '&redirect_uri=' + encodeURIComponent(redirect) +
      '&response_type=id_token' +
      '&scope=' + encodeURIComponent('openid email profile') +
      '&nonce=' + encodeURIComponent(nonce.hashed) +
      '&state=' + encodeURIComponent(state) +
      '&prompt=select_account';

    try { win.location.replace(url); } catch (e) {
      try { win.close(); } catch (e2) {}
      throw new Error('could not open Google: ' + e.message);
    }

    /* Wait for the callback page, for Google's own error, or for the person
       closing the window. A closed window is a decision, not a fault. */
    var token = await new Promise(function (resolve, reject) {
      var finished = false;
      function stop() {
        finished = true;
        window.removeEventListener('message', onMsg);
        clearInterval(watch);
      }
      function onMsg(ev) {
        if (ev.origin !== location.origin) return;
        var d = ev.data;
        if (!d || !d.ebf_google) return;
        if (d.ebf_google === 'token' && d.id_token) {
          /* The answer must belong to the request this window made. */
          if (d.state !== state) {
            stop();
            return reject(new Error('that sign-in did not match this one, so it was stopped'));
          }
          stop(); resolve(d.id_token);
        }
        else if (d.ebf_google === 'error') { stop(); reject(new Error(d.why || 'Google refused the sign-in')); }
      }
      window.addEventListener('message', onMsg);
      var watch = setInterval(function () {
        if (finished) return;
        if (win.closed) {
          stop();
          var q = new Error('cancelled');
          q.cancelled = true;
          reject(q);
        }
      }, 400);
      setTimeout(function () {
        if (finished) return;
        stop();
        try { win.close(); } catch (e) {}
        reject(new Error('Google did not answer in time'));
      }, 180000);
    });

    try { win.close(); } catch (e) {}
    await onCredential({ credential: token }, nonce.raw, true);
    return true;
  }

  window.EBFOneTap = {
    fedcmAvailable: fedcmAvailable,
    signInWithGoogle: signInWithGoogle,
    signInWithGoogleWindow: signInWithGoogleWindow,
    promptNow: async function () { await ensureInit(); return promptNow(); },
    renderButton: async function (el, opts) {
      if (!el) return false;
      await ensureInit();
      /* Belt as well as braces for the one-outstanding-request rule above.
         start() no longer prompts on the sign-in page, but a prompt raised on
         the page the visitor arrived from can still be outstanding when this
         page is restored from the back/forward cache. cancel() closes a live
         prompt and is a no-op when there is none; it does not sign anyone in
         and does not count as a refusal, so Google's cooldown is untouched. */
      try { google.accounts.id.cancel(); } catch (e) {}
      /* Set before renderButton, not after: a prompt queued behind this tick
         must find the flag already up. */
      buttonRendered = true;
      google.accounts.id.renderButton(el, Object.assign({
        type: 'standard',
        theme: 'filled_black',   // the only Google theme that sits in a dark gold room
        size: 'large',
        shape: 'pill',
        text: 'continue_with',
        logo_alignment: 'left'
      }, opts || {}));
      return true;
    },
    prompt: async function () {
      await ensureInit();
      google.accounts.id.prompt();
    }
  };

  /* Google draws One Tap at the top of the screen on a phone, and we do not
     get to choose where. Measured on an iPhone-sized viewport on 6 Dec 2026:
     after the cookie answer, the One Tap card sat over the header, and
     opening the menu showed a drawer whose first entries -- Home, About --
     were behind it. The visitor taps their own menu and part of it is
     covered by a Google box.

     The prompt is not removed: MJ's instruction is that the popups stay.
     It is dismissed the moment the visitor reaches for the menu, which is
     the one moment it is in the way. google.accounts.id.cancel() closes the
     prompt without signing anyone in or counting as a refusal, so Google's
     own cooldown is not triggered and it can offer again on a later visit. */
  function guardAgainstCoveringTheMenu() {
    document.addEventListener('click', function (ev) {
      var t = ev.target;
      if (!t || !t.closest) return;
      /* The burger is the phone case. On an iPad the full navigation is
         shown instead, and the measurement on 7 Dec found One Tap sitting
         over Sign In, Pro and Get Alerts at both 820px and 1180px -- so
         any reach for the header counts, not just the burger. */
      /* The bar is a bare <nav> element with no class of its own -- there is
         no <header>, no .site-header and no .nav on this site, which an
         earlier version of this guard assumed and so matched nothing at
         all. Checked against the live DOM on 7 Dec before relying on it. */
      if (!t.closest('nav, .nav-burger, [aria-controls="navDrawer"]')) return;
      try {
        if (window.google && google.accounts && google.accounts.id) {
          google.accounts.id.cancel();
        }
      } catch (e) { /* the prompt may already be gone; nothing to do */ }
    }, true);   // capture, so it runs before the drawer's own handler
  }

  /* Wait for the cookie banner to be answered, then offer. */
  /* On a phone the consent sheet and this prompt would otherwise arrive one
     on top of the other: answer the cookie question, and a Google box lands
     in the same second. Two popups back to back read as one broken page.
     A short pause lets the first one finish leaving before the second
     arrives. Desktop is unchanged -- there the gate is a centred dialog the
     visitor has already dealt with, and the timing was never a problem. */
  function onPhone() {
    return !!(window.matchMedia && matchMedia('(max-width:700px)').matches);
  }
  function startSoon() {
    if (onPhone()) { setTimeout(start, 2500); } else { start(); }
  }

  function waitForConsentThenStart() {
    if (signedIn()) return;
    if (answeredCookieBanner()) { startSoon(); return; }
    var began = Date.now();
    var timer = setInterval(function () {
      if (answeredCookieBanner()) { clearInterval(timer); startSoon(); }
      else if (Date.now() - began > WAIT_MS) { clearInterval(timer); }
    }, 500);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', waitForConsentThenStart);
  } else {
    waitForConsentThenStart();
  }
})();
