"""cmdtab.py <bin> <base> [decomp.c] : find V1 dispatch tables {u8 set,u8 id,u16 pad,req_fn,ack_fn} (12 bytes)
and V0 tables {u16 setid, u16 pad, fn} (8 bytes) in a raw Cortex-M image."""
import sys,struct,re
sys.stdout.reconfigure(encoding="utf-8",errors="replace")
d=open(sys.argv[1],"rb").read(); B=int(sys.argv[2],16)
names={}
if len(sys.argv)>3:
    t=open(sys.argv[3],encoding="utf-8",errors="replace").read()
    for p in re.split(r"(?m)^(?=// ===== )",t):
        m=re.match(r"// ===== (\S+) @ (\S+)",p)
        if m: names[int(m.group(2),16)]=[s[:60] for s in re.findall(r"// str: \S+ (.*)",p)][:2]
def isfn(v): return v==0 or (v&1 and B<=v<B+len(d))
def scan(esz):
    runs=[];o=0
    while o+esz<=len(d):
        n=0
        while o+(n+1)*esz<=len(d):
            e=d[o+n*esz:o+(n+1)*esz]
            if esz==12:
                s,i,pad,f1,f2=struct.unpack("<BBHII",e)
                ok=pad==0 and isfn(f1) and isfn(f2) and (f1 or f2)
            else:
                si,pad,f1=struct.unpack("<HHI",e)
                ok=pad==0 and f1&1 and B<=f1<B+len(d)
            if not ok: break
            n+=1
        if n>=3: runs.append((o,n)); o+=n*esz
        else: o+=4
    return runs
for esz in (12,8):
    for o,n in scan(esz):
        print(f"--- {'V1' if esz==12 else 'V0'} table @{B+o:08x}, {n} entries")
        for k in range(n):
            e=d[o+k*esz:o+(k+1)*esz]
            if esz==12:
                s,i,_,f1,f2=struct.unpack("<BBHII",e)
                print(f"  set=0x{s:02x} id=0x{i:02x} req={f1&~1:08x} ack={f2&~1:08x} {names.get(f1&~1,'')} {names.get(f2&~1,'') if f2 else ''}")
            else:
                si,_,f1=struct.unpack("<HHI",e)
                print(f"  id=0x{si&0xff:02x} set=0x{si>>8:02x} fn={f1&~1:08x} {names.get(f1&~1,'')}")
