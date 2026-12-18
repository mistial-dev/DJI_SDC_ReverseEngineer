"""fn.py <decomp.c> <FUN_name|addr> ... : print decompiled functions by name"""
import sys,re
sys.stdout.reconfigure(encoding="utf-8",errors="replace")
t=open(sys.argv[1],encoding="utf-8",errors="replace").read()
parts=re.split(r"(?m)^(?=// ===== )",t)
idx={}
for p in parts:
    m=re.match(r"// ===== (\S+) @ (\S+)",p)
    if m: idx[m.group(1)]=p; idx[m.group(2)]=p
for n in sys.argv[2:]:
    n=n.replace("FUN_","") if n not in idx else n
    print(idx.get(n) or idx.get("FUN_"+n) or f"// {n} not found\n")
