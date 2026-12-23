"""Specialize the independently parsed DX instruction tree to the uncompressed profile."""
import sys,re
sys.path.insert(0,'pilot-b')
from reader import seq,elem
def field(k,path=''):
 if k.startswith('"'):
  a,n=re.fullmatch(r'"([^"]+)"(\d+)',k).groups()
  for i in range(int(n)):field(a,path)
 elif k[0] in '<{(':
  print('{ int reps = bits(%d); for(int j=0;j<reps;j++) {'%{'<':1,'{':8,'(':16}[k[0]])
  field(k[1:-1],path)
  print('}}')
 elif k in elem:
  scale,ref,width,unit=elem[k]
  if k in 'WMOB WMOS YEAR MNTH DAYS HOUR MINU'.split():
   assert scale==ref==0
   print(f'{k}=num({width});')
  elif k in ['BORG','BUHD','SEQNUM']:
   assert unit=='CCITT IA5' and width%8==0 and width<72
   print(f'stringval({k},{width//8});')
  elif '--trace' in sys.argv and k in ('BULTIM','BBB'):
   assert unit=='CCITT IA5' and width==48
   print(f'stringval({k},6);')
  elif '--trace' in sys.argv and k in 'PMSL TMDP REHU WDIR HOVI 3HPC CHPT TOSD PRWE TOCC CORN RCYR RCMO RCDY RCHR RCMI'.split():
   i='PMSL TMDP REHU WDIR HOVI 3HPC CHPT TOSD PRWE TOCC CORN RCYR RCMO RCDY RCHR RCMI'.split().index(k)
   print(f'extra[{i}]=num({width});')
  elif '--trace' in sys.argv and k in ('CLAM','HOCB') and path=='BSYSCLD':
   print(f'if(j<4) extra[{16 if k=="CLAM" else 20}+j]=num({width}); else advance({width});')
  elif '--weather' in sys.argv and (k in ('PRES','TMDB','WSPD') or (path=='BSYWND1' and k=='TPMI')):
   if (scale,ref,width) != {'PRES':(-1,0,14),'TMDB':(2,0,16),'WSPD':(1,0,12),'TPMI':(0,-2048,12)}[k]:
    raise ValueError(k)
   print(f'{k}=num({width});')
  elif path=='BSYPCP2':
   assert (k,scale,ref,width) in [('TPHR',0,-2048,12),('TOPC',1,-1,14)]
   if k=='TPHR':print('check(n<30); v=num(12); periods[n]=v<0?-999:2048-v;')
   else:print('check(n<30); v=num(14); amounts[n++]=v<0?-9999:v-1;')
  else:print(f'advance({width});')
 elif k in seq:
  for a in seq[k]:field(a,k)
 else:raise ValueError(k)
field('NC000101')
