import re
t=open('host.c').read()
t,n=re.subn(r'(?s:(^static struct errunion_u32_\d+ fault_served__\d+\([^\n]*\) \{\n(?:(?!^\}).)*?)(Chain_below__\d+\(t\d+, )a1,)',r'\1\2(a1 ^ 1),',t,flags=re.M); assert n==1,n
open('host.c','w').write(t)
