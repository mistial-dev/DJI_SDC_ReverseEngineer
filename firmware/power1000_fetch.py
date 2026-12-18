"""Download and unpack the original DJI Power 1000 (dy301) firmware.

usage: power1000_fetch.py <out_dir>

The Power 1000 is not on the signed /getfile API that the other stations use. DJI Assistant 2 (Power Series)
reads a plain version list from https://mydjiflight.dji.com/links/links/dy301 and follows the "url" of each
entry. No signature, no account. Each package is a 0x76-byte header (magic 78 56 34 12) followed by a tar
file with one .bin per module; most modules carry the same A5 5A 55 AA header that fw_unpack.py understands.
"""
import io, json, os, sys, tarfile, urllib.request

LIST = "https://mydjiflight.dji.com/links/links/dy301"


def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=120).read()


def main(out):
    os.makedirs(out, exist_ok=True)
    raw = get(LIST)
    open(os.path.join(out, "dy301.txt"), "wb").write(raw)
    for e in json.loads(raw.decode("utf-8-sig"))["versionlist_dy301"]:
        url = e["url"].replace("http://", "https://")
        name = url.rsplit("/", 1)[1]
        pkg = get(url)
        open(os.path.join(out, name + ".bin"), "wb").write(pkg)
        d = os.path.join(out, name)
        os.makedirs(d, exist_ok=True)
        tar = tarfile.open(fileobj=io.BytesIO(pkg[0x76:]), mode="r:", ignore_zeros=True)
        for m in tar.getmembers():
            if m.isfile():
                open(os.path.join(d, os.path.basename(m.name)), "wb").write(tar.extractfile(m).read())
        print(e["version"], e["date"], name, len(pkg), "bytes ->", len(os.listdir(d)), "modules")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
