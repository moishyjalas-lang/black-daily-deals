#!/usr/bin/env python3
"""Write rows into the database from a GitHub Actions job.

    import ingest
    ingest.send("catalog_items.upsert", rows)

No secret is involved. The job asks GitHub for a short-lived identity token
(OIDC), signed by GitHub, and the ingest edge function checks that signature,
the repository and the branch before it writes anything. The workflow needs

    permissions:
      id-token: write

and nothing else. Outside GitHub Actions there is no token, so send() raises
rather than pretending the write happened.

Every call either writes every row or raises. A job that cannot write must
fail loudly: a silent skip is how data went stale for days before.
"""
import json
import os
import time
import urllib.error
import urllib.request

INGEST_URL = "https://ncdmhmgkurfphdrjvhin.supabase.co/functions/v1/ingest"
AUDIENCE = "ebf-ingest"
CHUNK = 2000

_token = {"value": None, "at": 0.0}


class IngestError(RuntimeError):
    pass


def _oidc_token():
    # GitHub tokens last about 5 minutes; refresh well before that.
    if _token["value"] and time.time() - _token["at"] < 180:
        return _token["value"]
    req_url = os.environ.get("ACTIONS_ID_TOKEN_REQUEST_URL")
    req_tok = os.environ.get("ACTIONS_ID_TOKEN_REQUEST_TOKEN")
    if not req_url or not req_tok:
        raise IngestError("no GitHub identity: run inside GitHub Actions with "
                          "'permissions: id-token: write'")
    req = urllib.request.Request(req_url + "&audience=" + AUDIENCE,
                                 headers={"Authorization": "bearer " + req_tok})
    with urllib.request.urlopen(req, timeout=30) as r:
        _token["value"] = json.loads(r.read().decode("utf-8"))["value"]
    _token["at"] = time.time()
    return _token["value"]


def available():
    return bool(os.environ.get("ACTIONS_ID_TOKEN_REQUEST_URL"))


def send(op, rows):
    """Write rows with one operation. Returns the number written."""
    rows = list(rows)
    written = 0
    for i in range(0, max(len(rows), 1), CHUNK):
        part = rows[i:i + CHUNK]
        body = json.dumps({"op": op, "rows": part}).encode("utf-8")
        for attempt in range(3):
            req = urllib.request.Request(
                INGEST_URL, data=body, method="POST",
                headers={"Content-Type": "application/json",
                         "x-github-oidc": _oidc_token()})
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    res = json.loads(r.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", "replace")[:400]
                # a refusal is a decision, not a hiccup: never retry it
                if e.code in (400, 401, 403):
                    raise IngestError("%s refused (%d): %s" % (op, e.code, detail))
                if attempt == 2:
                    raise IngestError("%s failed (%d): %s" % (op, e.code, detail))
            except (urllib.error.URLError, OSError) as e:
                if attempt == 2:
                    raise IngestError("%s unreachable: %s" % (op, e))
            time.sleep(5 * (attempt + 1))
        if not res.get("ok"):
            raise IngestError("%s: %s" % (op, res))
        written += int(res.get("written", 0))
    return written


def call(body):
    """One request to the ingest door that is not a table write (the shared
    Amazon budget: amazon.take / amazon.note). Returns the JSON answer."""
    data = json.dumps(body).encode("utf-8")
    for attempt in range(3):
        req = urllib.request.Request(
            INGEST_URL, data=data, method="POST",
            headers={"Content-Type": "application/json", "x-github-oidc": _oidc_token()})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                res = json.loads(r.read().decode("utf-8"))
            if not res.get("ok"):
                raise IngestError("%s: %s" % (body.get("op"), res))
            return res
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300]
            if e.code in (400, 401, 403) or attempt == 2:
                raise IngestError("%s refused (%d): %s" % (body.get("op"), e.code, detail))
        except (urllib.error.URLError, OSError) as e:
            if attempt == 2:
                raise IngestError("%s unreachable: %s" % (body.get("op"), e))
        time.sleep(3 * (attempt + 1))
