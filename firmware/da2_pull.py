"""Pull DJI Power-series firmware manifests and module files via the DJI Assistant 2 endpoints.
usage: da2_pull.py <out_dir> <product_id> [<product_id> ...]
For each product: version list -> per-version manifest (cfg xml) -> each module file, md5-checked.
"""
import sys, os, json, hashlib, re, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import da2_fw

SIG_VARIANTS = ("fw",)


def get(path, params, variant="pid+ver+token"):
    p = dict(params)
    p.setdefault("token", "")
    if variant in ("pid+token", "fw"):
        raw = da2_fw.SALT + p.get("product_id", "") + p["token"]
        if variant == "fw":  # salt + product_id + product_version + module_id + module_version + token
            raw = da2_fw.SALT + p["product_id"] + p["product_version"] + p["module_id"] + p["module_version"] + p["token"]
        import urllib.parse, urllib.request
        p["signature"] = hashlib.md5(raw.encode()).hexdigest()
        req = urllib.request.Request(da2_fw.HOST + path + "?" + urllib.parse.urlencode(p), headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, r.read()
    return da2_fw.call(path, p, "GET")


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    out = sys.argv[1]
    for pid in sys.argv[2:]:
        d = os.path.join(out, pid)
        os.makedirs(d, exist_ok=True)
        st, body = get("/getfile/getallfile", {"product_id": pid, "account": "", "eng": "false", "country": "US"}, "pid+token")
        try:
            versions = [v["product_version"] for v in json.loads(body)]
        except Exception:
            print(pid, "no list:", body[:120]); continue
        open(os.path.join(d, "versions.json"), "wb").write(body)
        for ver in versions:
            vd = os.path.join(d, ver)
            os.makedirs(vd, exist_ok=True)
            st, cfg = get("/getfile/download", {"product_id": pid, "product_version": ver, "account": "", "eng": "false"})
            if cfg.startswith(b"IM*H"):  # signed manifest (.cfg.sig); XML payload is stored in the clear when not encrypted
                open(os.path.join(vd, f"{pid}_{ver}.cfg.sig"), "wb").write(cfg)
                i = cfg.find(b"<?xml")
                if i < 0:
                    print(pid, ver, "signed manifest saved, payload not plaintext"); continue
                j = cfg.rfind(b"</dji>")
                cfg = cfg[i:j + 6]
            elif not cfg.lstrip().startswith(b"<?xml"):
                print(pid, ver, "no manifest:", cfg[:120]); continue
            open(os.path.join(vd, f"{pid}_{ver}.cfg.xml"), "wb").write(cfg)
            text = cfg.decode("utf-8", "replace")
            for m in re.finditer(r'<module ([^>]*)>([^<]+)</module>', text):
                a = dict(re.findall(r'(\w+)="([^"]*)"', m.group(1)))
                fn = m.group(2).strip()
                mid, name, mver, md5 = a["id"], a.get("name", "").strip(), a["version"], a["md5"]
                dest = os.path.join(vd, fn)
                if os.path.exists(dest) and hashlib.md5(open(dest, "rb").read()).hexdigest() == md5:
                    print(pid, ver, name, fn, "cached"); continue
                ok = False
                for variant in SIG_VARIANTS:
                    st, data = get("/getfile/firmware", {"product_id": pid, "product_version": ver, "module_id": mid,
                                                          "module_version": mver, "filename": fn, "account": ""}, variant)
                    if hashlib.md5(data).hexdigest() == md5:
                        open(dest, "wb").write(data); ok = True; break
                print(pid, ver, f"{name}({mid})", fn, len(data), "OK" if ok else "FAIL " + repr(data[:100]))
                time.sleep(0.3)


if __name__ == "__main__":
    main()
