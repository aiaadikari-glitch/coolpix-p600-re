import sys,json; sys.path.insert(0,'tools')
import zb
from capstone.mips import *
cg=json.load(open('analysis/zb_callgraph.json'))
# provisional names
NAMES={
 0x841e248c:'Inflater_Init?',0x841e2538:'Inflater_Q?',0x841e2608:'SegmentInflate',
 0x841f24c0:'IS_a',0x841f28dc:'IS_b',0x841f297c:'IS_c',
 0x841f2c58:'IP_a',0x841f2cd8:'IP_alloc',0x841f30d4:'IP_c',0x841f3180:'IP_d',
 0x841f334c:'IP_e',0x841f369c:'IP_f',0x841f38d4:'IP_g',0x841f398c:'IP_h',
 0x841f3a58:'ISD_a',0x841f3af0:'ISD_b',
}
def nm(va): return NAMES.get(va, '0x%08x'%va)
def dump(st, cap=0x6000):
    print("==== %s  @0x%08x  (end~0x%08x) ===="%(nm(st),st,zb.func_end(st)))
    for ins,const in zb.regwalk(st,cap):
        ann=''
        m=ins.mnemonic; ops=ins.operands
        if m in ('jal','bal') and ops:
            ann='   -> '+nm(ops[0].imm)
        elif const is not None:
            s=zb.strat(const)
            if s is not None: ann='   ; "%s"'%s
            elif const in NAMES: ann='   ; &'+NAMES[const]
            else: ann='   ; =0x%08x'%const
        print("  0x%08x  %-9s %-28s%s"%(ins.address,m,ins.op_str,ann))
for a in sys.argv[1:]:
    dump(int(a,16))
    print()
