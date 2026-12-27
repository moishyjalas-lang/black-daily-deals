/* Everyday Black Friday — cookie consent.
 * A REAL consent gate (not a fake banner): it remembers the visitor's choice
 * and only releases non-essential tech when they allow it. Essential always
 * runs. Google Analytics 4 loads ONLY inside the allowed branch, so "Essential
 * Only" genuinely means no GA cookie is ever set. Self-contained: injects its
 * own styles + markup, and uses absolute paths so it also works on /deal/
 * pages. Matches the
 * brand (gold, Playfair). Edit text/colors here anytime.
 */
(function () {
  var KEY = 'ebf_cookie_consent';
  var VERSION = '1'; // bump only when our cookie use materially changes -> re-ask

  function load() {
    try { return JSON.parse(localStorage.getItem(KEY)); } catch (e) { return null; }
  }
  function store(prefs) {
    prefs.version = VERSION;
    prefs.at = new Date().toISOString();
    try { localStorage.setItem(KEY, JSON.stringify(prefs)); } catch (e) {}
    apply(prefs);
    // The link is for people who have answered, so it appears the moment they
    // do rather than waiting for their next page view.
    addFooterLink();
  }
  // Google Analytics 4. Loaded ONLY from inside the allowed branch below, so
  // "Essential Only" genuinely means no GA cookie is ever set. Added 29 Nov 2026
  // because the site had no analytics at all and affiliate networks were judging
  // us on a placeholder figure of 499 visitors.
  var GA_ID = 'G-KQWKG4HXZ6';
  var gaStarted = false;
  function startAnalytics() {
    if (gaStarted || window.gtag) { return; }
    gaStarted = true;
    var s = document.createElement('script');
    s.async = true;
    s.src = 'https://www.googletagmanager.com/gtag/js?id=' + GA_ID;
    document.head.appendChild(s);
    window.dataLayer = window.dataLayer || [];
    window.gtag = function () { window.dataLayer.push(arguments); };
    window.gtag('js', new Date());
    window.gtag('config', GA_ID);
  }

  // Release non-essential tech ONLY when allowed.
  function apply(prefs) {
    if (prefs && prefs.analytics) {
      startAnalytics();
    }
    // Rejected categories are simply never loaded.
  }

  var CSS = [
    /* DELIBERATE: a full-screen gate, not a bottom bar. The blurred pane over
       the whole page is the design MJ asked for -- the visitor answers Accept
       All or Essential Only before using the site. This was changed to a
       bottom bar on 30 Nov 2026 because a department page looked dead behind
       it; that page was actually dark because build-department-hubs.py never
       loaded hallway.js, which was fixed in the same commit. The background is
       there now, so the blur sits over the showroom instead of flat black.
       Do not turn this back into a bar without MJ saying so.

       6 Dec 2026 -- MJ said so, for PHONES ONLY. His words on the call:
       "we're not changing our pop-ups, they're crucial", and then, asked
       about phones, "in the phone, you could change it". So the gate below
       is untouched on laptops, desktops and iPad landscape: full screen,
       blurred, answered before use, exactly as designed. The @media block at
       the very bottom of this CSS -- and nothing else -- turns it into a
       bottom sheet at 700px and under, so it stops covering the deals on a
       phone. Measured first: audit-devices.py showed ebf-cc(FULL) at 375,
       393, 412 and 820 px, covering the header, Sign In and Menu.
       Keep the two cases separate. Do not "simplify" them into one. */
    '#ebf-cc{position:fixed;inset:0;z-index:99999;display:none;align-items:center;justify-content:center;padding:20px;background:rgba(12,10,8,.6);backdrop-filter:blur(7px);-webkit-backdrop-filter:blur(7px);}',
    '#ebf-cc.ebf-cc-show{display:flex;}',
    '#ebf-cc *{box-sizing:border-box;}',
    '.ebf-cc-card{width:100%;max-width:560px;background:#2a2622;border:1px solid rgba(213,160,71,.22);border-radius:24px;padding:36px 34px 30px;text-align:center;box-shadow:0 36px 90px rgba(0,0,0,.6);font-family:"DM Sans",system-ui,-apple-system,sans-serif;}',
    '.ebf-cc-logo{display:flex;align-items:center;justify-content:center;margin-bottom:16px;}',
    '.ebf-cc-logo img{height:42px;width:auto;filter:drop-shadow(0 0 10px rgba(237,170,64,.3));}',
    '.ebf-cc-h{font-family:"Playfair Display",Georgia,serif;font-size:30px;font-weight:700;color:#f4d18b;margin:0 0 14px;}',
    '.ebf-cc-p{font-size:16px;line-height:1.55;color:#e3d9cb;margin:0 0 26px;}',
    '.ebf-cc-p a{color:#e9bf72;text-decoration:underline;font-weight:600;}',
    '.ebf-cc-btns{display:flex;gap:14px;justify-content:center;}',
    '.ebf-cc-btns button{flex:1;max-width:220px;padding:15px 22px;border-radius:40px;font-size:16px;font-weight:700;cursor:pointer;font-family:inherit;border:1px solid transparent;transition:transform .12s ease,filter .12s ease;}',
    '.ebf-cc-btns button:hover{transform:translateY(-1px);}',
    '.ebf-cc-essential{background:transparent;border-color:rgba(230,220,205,.35);color:#efe6d7;}',
    '.ebf-cc-essential:hover{border-color:rgba(230,220,205,.6);}',
    '.ebf-cc-accept{background:linear-gradient(180deg,#f4d699,#e6b65a);color:#2a2012;}',
    '.ebf-cc-accept:hover{filter:brightness(1.05);}',
    '@media(max-width:480px){.ebf-cc-card{padding:28px 22px;}.ebf-cc-h{font-size:25px;}.ebf-cc-btns{flex-direction:column;}.ebf-cc-btns button{max-width:none;}}',

    /* ---- PHONES AND SMALL TABLETS ONLY (<=700px) ----------------------
       Per MJ, 6 Dec 2026: the popup stays, it just stops covering the
       deals. A bottom sheet instead of a full-screen blur. Nothing above
       700px is affected, so the desktop gate is exactly as he designed it.
       Google's own guidance asks for "banners that take up only a small
       fraction of the screen" rather than a dialog over the content, and
       says an intrusive one "may lead to poor search performance":
       https://developers.google.com/search/docs/appearance/avoid-intrusive-interstitials
       Analytics still load only after an answer, so browsing while the
       sheet is up sets no cookie. Both buttons stay equally prominent --
       refusing has to be as easy as accepting.
       -------------------------------------------------------------------- */
    '@media(max-width:700px){',
      /* Bottom-aligned, no dim, no blur.
         top:auto and pointer-events are BOTH needed, and the second one is
         not belt-and-braces. The desktop rule is `inset:0`, so the wrapper
         still spans the whole screen even when it is transparent and the
         card sits at the bottom -- an invisible sheet of glass over the
         page. The first run of this change measured the header search box
         as "COVERED by ebf-cc" at 375px and 393px: the deals were visible
         and nothing was tappable, which is worse than the full-screen gate
         because it looks fine. The wrapper ignores taps; the card takes
         them. Keep both lines. */
      '#ebf-cc{align-items:flex-end;justify-content:stretch;padding:0;',
        'top:auto;bottom:0;left:0;right:0;pointer-events:none;',
        'background:transparent;backdrop-filter:none;-webkit-backdrop-filter:none;}',
      '.ebf-cc-card{pointer-events:auto;}',
      '.ebf-cc-card{max-width:none;border-radius:16px 16px 0 0;',
        'border-left:none;border-right:none;border-bottom:none;',
        'border-top:1px solid rgba(213,160,71,.3);',
        'padding:16px 16px calc(14px + env(safe-area-inset-bottom));',
        'text-align:left;box-shadow:0 -14px 40px rgba(0,0,0,.55);}',
      /* the logo is decoration here and the screen is short: drop it */
      '.ebf-cc-logo{display:none;}',
      '.ebf-cc-h{font-size:17px;margin:0 0 6px;}',
      '.ebf-cc-p{font-size:13.5px;line-height:1.45;margin:0 0 12px;}',
      /* side by side, not stacked: two stacked 15px-tall buttons plus text
         was what pushed this over a third of an iPhone SE screen */
      '.ebf-cc-btns{flex-direction:row;gap:10px;}',
      /* 44px is Apple's minimum hit target, and WCAG 2.2 AA needs 24px */
      '.ebf-cc-btns button{flex:1 1 0;max-width:none;min-height:44px;',
        'padding:11px 14px;font-size:14.5px;}',
    '}',
    /* Someone who sets a large system font should not lose the buttons. */
    '@media(max-width:700px) and (max-height:520px){',
      '.ebf-cc-p{display:none;}',
      '.ebf-cc-card{padding-top:13px;}',
    '}'
  ].join('');

  var HTML =
    '<div class="ebf-cc-card">' +
      '<div class="ebf-cc-logo"><img src="/assets/logo-ebf-128.png" alt="Everyday Black Friday" width="128" height="128" loading="eager"></div>' +
      '<h2 class="ebf-cc-h">We value your privacy.</h2>' +
      '<p class="ebf-cc-p">We use cookies to improve your experience, analyze traffic, and for affiliate partnerships. You can manage choices or read our <a href="/privacy.html">Privacy Policy</a>.</p>' +
      '<div class="ebf-cc-btns">' +
        '<button id="ebf-cc-essential" type="button">Essential Only</button>' +
        '<button id="ebf-cc-accept" type="button">Accept All</button>' +
      '</div>' +
    '</div>';

  function byId(id) { return document.getElementById(id); }
  function show() { var n = byId('ebf-cc'); if (n) n.classList.add('ebf-cc-show'); }
  function hide() { var n = byId('ebf-cc'); if (n) n.classList.remove('ebf-cc-show'); }

  function init() {
    var style = document.createElement('style');
    style.textContent = CSS;
    document.head.appendChild(style);

    var wrap = document.createElement('div');
    wrap.id = 'ebf-cc';
    wrap.setAttribute('role', 'dialog');
    /* aria-modal says "nothing behind this is reachable". That is true of the
       desktop gate and false of the phone bottom sheet, where the page stays
       usable on purpose. Claiming it on a phone makes a screen reader hide
       the rest of the page from the visitor while they can plainly scroll it.
       So it is set from the same 700px line the CSS uses. */
    if (!window.matchMedia || !matchMedia('(max-width:700px)').matches) {
      wrap.setAttribute('aria-modal', 'true');
    }
    wrap.setAttribute('aria-label', 'Privacy and cookies');
    wrap.innerHTML = HTML;
    document.body.appendChild(wrap);

    byId('ebf-cc-accept').addEventListener('click', function () {
      store({ essential: true, analytics: true, marketing: true });
      hide();
    });
    byId('ebf-cc-essential').addEventListener('click', function () {
      store({ essential: true, analytics: false, marketing: false });
      hide();
    });

    var saved = load();
    if (!saved || saved.version !== VERSION) { show(); } else { apply(saved); }
    addFooterLink();
  }

  // Let a footer "Cookie choices" link reopen it: onclick="EBFCookies.reopen()"
  window.EBFCookies = { reopen: show, get: load };

  /* ...and put that link there, because nothing ever called it.
     The comment above describes a control that was never built: `EBFCookies`
     appeared in 0 of the 12,774 HTML files that load this script, so once a
     visitor answered the gate there was no way anywhere on the site to change
     the answer for the life of that localStorage entry.

     Injected rather than added to a footer template: there are many builders
     and only 6,338 of the pages carry a /privacy.html link to sit beside, but
     12,772 of the 12,774 have a <footer>. It inherits the footer's own font
     and colour, and only appears once the visitor has answered -- before that
     the banner itself is on screen and a link to reopen it would be noise. */
  function addFooterLink() {
    if (!load()) return;
    if (document.querySelector('.ebf-cookie-link')) return;
    var foot = document.querySelector('footer');
    if (!foot) return;
    var a = document.createElement('a');
    a.className = 'ebf-cookie-link';
    a.href = '#';
    a.textContent = 'Cookie choices';
    a.style.cssText = 'color:inherit;opacity:.75;text-decoration:underline;' +
      'cursor:pointer;font:inherit;';
    a.addEventListener('click', function (e) { e.preventDefault(); show(); });
    foot.appendChild(document.createTextNode(' \u00b7 '));
    foot.appendChild(a);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
