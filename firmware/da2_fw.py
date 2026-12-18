"""Query DJI Assistant 2 (Power Series) firmware endpoints the way DJIChargingCaseService.dll does.
Host and salt are the two obfuscated strings in the DJIServerApi constructor (v2.0.4); da2_salt.py
recovers them from your own install into da2_secrets.json.
signature = md5(salt + product_id + product_version + token)   [token empty when not logged in]
usage: da2_fw.py GET <path> key=value ...   e.g. da2_fw.py GET /getfile/getallfile product_id=dy201 account= eng=false country=US
(getallfile is signed without the version, which da2_pull.py handles; use that for real downloads)
"""
import sys, os, json, hashlib, urllib.parse, urllib.request

def _secrets():
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "da2_secrets.json")
    if not os.path.exists(p):
        sys.exit("da2_secrets.json not found: run da2_salt.py on your DJIChargingCaseService.dll first")
    return json.load(open(p))

_S = _secrets()
HOST, SALT = _S["HOST"], _S["SALT"]

def call(path, params, method="POST"):
    p = dict(params)
    p.setdefault("token", "")
    sig = hashlib.md5((SALT + p.get("product_id", "") + p.get("product_version", "") + p["token"]).encode()).hexdigest()
    p["signature"] = sig
    q = urllib.parse.urlencode(p)
    url = HOST + path
    if method == "GET":
        req = urllib.request.Request(url + "?" + q)
    else:
        req = urllib.request.Request(url, data=q.encode(), headers={"Content-Type": "application/x-www-form-urlencoded"})
    req.add_header("User-Agent", "Mozilla/5.0")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    method = "POST"
    args = sys.argv[1:]
    if args[0] in ("GET", "POST"):
        method = args.pop(0)
    path = args[0]
    params = dict(a.split("=", 1) for a in args[1:])
    st, body = call(path, params, method)
    print(st, body[:200000].decode("utf-8", "replace"))

