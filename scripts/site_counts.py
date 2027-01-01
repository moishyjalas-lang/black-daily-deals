"""The site's headline counts, read as one small row.

Counting ~46,000 rows through the public API ran into the public role's
3-second limit whenever the database was slow, and three jobs failed on it
on 1 Jan 2027 while the site itself was fine. The database now counts once
every five minutes (ops.refresh_site_counts, cron ebf-site-counts) and this
reads the result: public.site_counts().

    priced_total, priced_amazon, deals_live, deals_live_amazon,
    counted_at, age_minutes

A 500/502/503/504 is tried three times before it counts as an answer.
"""
import json
import os
import time
import urllib.error
import urllib.request

URL = "https://ncdmhmgkurfphdrjvhin.supabase.co/rest/v1/rpc/site_counts"
KEY = os.environ.get("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_JlZwPcWeKy6vgN8LH8jSFw_zXZUx_2j")

# The database recounts every 5 minutes. Older than this means the counter
# itself has stopped, which is worth saying in its own words.
STALE_MINUTES = 20


def read():
    last = None
    for attempt in range(3):
        req = urllib.request.Request(URL, data=b"{}", method="POST", headers={
            "apikey": KEY, "Authorization": "Bearer " + KEY,
            "content-type": "application/json", "accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            last = e
            if e.code not in (500, 502, 503, 504):
                raise
        except (urllib.error.URLError, OSError) as e:
            last = e
        if attempt < 2:
            time.sleep((5, 15)[attempt])
    raise last
