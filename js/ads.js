/* Everyday Black Friday — sponsored slots.
   ====================================================================
   MJ's rules for this file, from the call on 9 Dec 2026:

     1. Ads sit LOW on every page. Nobody scrolls past an ad to reach a
        deal. He accepted that low slots earn less; the point of this is
        the professional finish, not the money.
     2. Nothing on the beauty showroom and nothing on a deal page. The
        showroom is the thing he designed to look premium, and a deal
        page exists to get the click to the store.
     3. It has to look like part of the site: the same warm glass panel
        with the soft gold edge, not a white box stuck on top.
     4. "Members from the $8 won't see that" -- his words. A paying
        Everyday Plus member never gets an ad.

   RULE 4 IS THE ONE THAT DECIDES HOW THIS FILE IS WRITTEN.

   Everyday Plus is SOLD as ad-free. So the question is not "hide the ad
   once we discover they are a member" -- by then Google's script has
   already loaded and the member has already seen it. The ad script must
   not load AT ALL until we are sure the visitor is not paying us.

   That is why nothing here is in the page's <head>. The slot is inert
   markup, and this file decides whether to ever fetch Google's script.

   Three states, deliberately:

     - No session at all  -> a signed-out visitor. The vast majority.
       They cannot be a member, so the ad loads immediately.
     - Cached user, pro   -> a member. Remove the slot, load nothing.
     - A session but no resolved answer -> we DO NOT KNOW. This happens
       on the department hubs and type pages, which deliberately do not
       load shared.js (page_shell.py, 6 Dec: sign-in popups stay off the
       pages that never had them). So we ask the profiles table
       ourselves before deciding. If that check fails for any reason, we
       show NO ad. An unanswered question resolves in the member's
       favour, because charging someone for ad-free and then showing
       them an ad is worse than losing a fraction of a cent.
   ==================================================================== */
(function () {
  'use strict';

  var CLIENT = 'ca-pub-7602286334831418';
  var SCRIPT = 'https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=' + CLIENT;

  function slots() {
    return [].slice.call(document.querySelectorAll('.ebf-ad[data-ad-slot]'));
  }

  function drop() {
    slots().forEach(function (el) { el.parentNode && el.parentNode.removeChild(el); });
  }

  /* Google's script is fetched once, and only from here. */
  var loading = false;
  function loadGoogle(then) {
    if (window.adsbygoogle && !loading) { then(); return; }
    if (loading) { setTimeout(function () { loadGoogle(then); }, 300); return; }
    loading = true;
    var s = document.createElement('script');
    s.async = true;
    s.src = SCRIPT;
    s.crossOrigin = 'anonymous';
    s.onload = function () { loading = false; then(); };
    s.onerror = function () { loading = false; drop(); };   /* blocked or offline: leave no empty frame */
    document.head.appendChild(s);
  }

  function fill() {
    var list = slots();
    if (!list.length) return;
    loadGoogle(function () {
      list.forEach(function (el) {
        try {
          el.removeAttribute('hidden');
          (window.adsbygoogle = window.adsbygoogle || []).push({});
        } catch (e) { /* one bad slot must not take the others down */ }
      });
    });
  }

  function cachedUser() {
    try { return JSON.parse(localStorage.getItem('bdd_user') || 'null'); } catch (e) { return null; }
  }
  function session() {
    try { return JSON.parse(localStorage.getItem('ebf_sb_session') || 'null'); } catch (e) { return null; }
  }

  /* The hubs have no shared.js, so this asks the same question shared.js
     asks: does this person's profile row say is_pro? */
  function askProfile(sess) {
    var cfg = window.EBF_SUPABASE || {};
    if (!cfg.url || !cfg.publishableKey || !sess || !sess.access_token) { drop(); return; }
    var head = { apikey: cfg.publishableKey, Authorization: 'Bearer ' + sess.access_token };
    fetch(cfg.url + '/auth/v1/user', { headers: head })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (au) {
        if (!au || !au.id) { drop(); return; }   /* cannot tell -> no ad */
        return fetch(cfg.url + '/rest/v1/profiles?select=is_pro&id=eq.' + au.id, { headers: head })
          .then(function (r) { return r.ok ? r.json() : null; })
          .then(function (rows) {
            if (!rows || !rows[0]) { drop(); return; }   /* cannot tell -> no ad */
            if (rows[0].is_pro) { drop(); return; }      /* paying member   -> no ad */
            fill();
          });
      })
      .catch(function () { drop(); });
  }

  function start() {
    if (!slots().length) return;

    var u = cachedUser();
    if (u && u.pro) { drop(); return; }

    var sess = session();
    if (!sess) { fill(); return; }        /* signed out: cannot be a member */

    /* Signed in. A cached profile we actually read is good enough. */
    if (u && u.profileState === 'ok') { fill(); return; }
    askProfile(sess);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start);
  } else {
    start();
  }
})();
