import sys; sys.path.insert(0,'tools')
import zb
from capstone.mips import *
NAMES={0x841f24c0:'IS_pump',0x841f28dc:'IS_b',0x841f297c:'IS_feed?',
 0x841f2c58:'IP_status',0x841f2cd8:'IP_setup',0x841f30d4:'IP_d',0x841f3180:'IP_e',
 0x841f334c:'IP_kick',0x841f369c:'IP_create',0x841f38d4:'IP_g',0x841f398c:'IP_h',
 0x841f2ac4:'IP_setaddr',0x841f3a58:'ISD_a',0x841f3af0:'ISD_b'}
def nm(va): return NAMES.get(va,'0x%08x'%va)
def dump(st,cap=0x4000):
    regs={}
    print("==== %s @0x%08x ===="%(nm(st),st))
    for ins in zb.disasm_func(st,cap):
        m=ins.mnemonic; ops=ins.operands; ann=''
        # mem access base resolve
        memaddr=None
        if m in ('lw','sw','lh','sh','lb','sb','lbu','lhu') and len(ops)==2 and ops[1].type==MIPS_OP_MEM and ops[1].mem.base in regs:
            memaddr=(regs[ops[1].mem.base]+ops[1].mem.disp)&0xffffffff
            if 0xb9800000<=memaddr<0xb9800100: ann='   ; HWREG +0x%02x'%(memaddr-0xb9800000)
            else:
                s=zb.strat(memaddr)
                if s: ann='   ; ->"%s"'%s
                elif memaddr>=0xc0000000: ann='   ; [0x%08x]'%memaddr
        if m in ('jal','bal') and ops: ann='   -> '+nm(ops[0].imm)
        if m in ('lui',) and ops: regs[ops[0].reg]=ops[1].imm<<16
        elif m in('addiu','ori') and len(ops)==3 and ops[1].type==MIPS_OP_REG and ops[2].type==MIPS_OP_IMM and ops[1].reg in regs:
            regs[ops[0].reg]=(regs[ops[1].reg]+ops[2].imm)&0xffffffff
            s=zb.strat(regs[ops[0].reg])
            if s and not ann: ann='   ; "%s"'%s
            elif regs[ops[0].reg]>=0xb0000000 and not ann: ann='   ; =0x%08x'%regs[ops[0].reg]
        elif m=='move' and len(ops)==2 and ops[1].type==MIPS_OP_REG:
            if ops[1].reg in regs: regs[ops[0].reg]=regs[ops[1].reg]
            else: regs.pop(ops[0].reg,None)
        elif ops and ops[0].type==MIPS_OP_REG and m!='lui': regs.pop(ops[0].reg,None)
        print("  0x%08x  %-9s %-26s%s"%(ins.address,m,ins.op_str,ann))
    print()
for a in sys.argv[1:]: dump(int(a,16))
