#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int main(void) { char *s=NULL; size_t z=0; long long n=0,c[4]={0}; int cols[]={58,274,280,322}; while(getline(&s,&z,stdin)>0){if(!strncmp(s,"STATION|",8))continue; n++; char *p=s; int f=1,j=0; while(*p && j<4){char *q=strchr(p,'|'); if(!q) break; if(f==cols[j]){if(q-p==3 && !memcmp(p,"412",3)) c[j]++; j++;} p=q+1; f++;} if(j!=4){fprintf(stderr,"short row %lld\n",n);return 1;} } printf("rows %lld source_412 col58 %lld col274 %lld col280 %lld col322 %lld\n",n,c[0],c[1],c[2],c[3]); return ferror(stdin)?1:0; }
