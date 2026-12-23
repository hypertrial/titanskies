#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
static void check(int ok){if(!ok){fprintf(stderr,"unsupported framing or data\n");exit(2);}}
static const unsigned char *ptr;
static int at,total;
static void advance(int n){check(n>=0 && at+n<=total);at+=n;}
static int bits(int n){int v=0; check(n<=16 && at+n<=total);while(n--){v=(v<<1)|((ptr[at/8]>>(7-at%8))&1);at++;}return v;}
static int num(int n){int v=bits(n);return v==((1<<n)-1)?-1:v;}
static void stringval(char* s,int n){int missing=1;for(int i=0;i<n;i++){int v=bits(8);missing &= v==255;s[i]=(char)v;}while(n>0&&s[n-1]==' ')n--;s[n]=0;if(missing||!n)strcpy(s,"-");}
static int wide(const unsigned char *p){return (p[0]<<16)|(p[1]<<8)|p[2];}
static long nb=0,ns=0,nr=0;
static void subset(void){
 int WMOB=-1,WMOS=-1,YEAR=-1,MNTH=-1,DAYS=-1,HOUR=-1,MINU=-1;
 int v,n=0,periods[30],amounts[30];char BORG[9]="-",BUHD[9]="-",SEQNUM[9]="-";
#ifdef WEATHER
 int PRES=-1,TMDB=-1,WSPD=-1,TPMI=-1;
#endif
#ifdef TRACE_FIELDS
 char BULTIM[9]="-",BBB[9]="-";
 int extra[24];
 for(int i=0;i<24;i++)extra[i]=-1;
#endif
 #include "tree.inc"
 int pad=bits(8);check(pad<=15 && at+pad==total);
#ifdef TRACE_FIELDS
 printf("%d|%04d%02d%02d%02d%02d|%s|%s|%s|%d|%d|%d|%d|%ld|%ld|%s|%s",
    WMOB<0||WMOS<0?-1:WMOB*1000+WMOS,YEAR,MNTH,DAYS,HOUR,MINU,BORG,BUHD,SEQNUM,TMDB,WSPD,PRES,TPMI,nb,ns,BULTIM,BBB);
 for(int i=0;i<24;i++)printf("|%d",extra[i]);
 printf("|%d|",n);
 for(int i=0;i<n;i++)printf("%s%d:%d",i?",":"",periods[i],amounts[i]);
 putchar('\n');
 return;
#endif
#ifdef ORDER_AUDIT
 printf("%d|%04d%02d%02d%02d%02d|%s|%s|%s|%d|%d|%d|%d|%ld|%ld\n",
    WMOB<0||WMOS<0?-1:WMOB*1000+WMOS,YEAR,MNTH,DAYS,HOUR,MINU,BORG,BUHD,SEQNUM,TMDB,WSPD,PRES,TPMI,nb,ns);
 return;
#endif
 if(WMOB<0||WMOS<0||YEAR<0||MNTH<0||DAYS<0||HOUR<0||MINU<0)return;
 nr++;
 printf("%05d %04d%02d%02d%02d%02d %s %s %s",WMOB*1000+WMOS,YEAR,MNTH,DAYS,HOUR,MINU,BORG,BUHD,SEQNUM);
 for(int j=0;j<n;j++)printf(" %d %d",periods[j],amounts[j]);
#ifdef WEATHER
 printf("|%d|%d|%d|%d",TMDB,WSPD,PRES,TPMI);
#endif
 putchar('\n');
}
static unsigned char b[16777216];
int main(void){
 int c;
 while((c=getchar())!=EOF){
  if(c!='B')continue;
  check(fread(b+1,1,7,stdin)==7 && memcmp(b+1,"UFR",3)==0);
  int n=wide(b+4);check(n>=24 && fread(b+8,1,n-8,stdin)==(size_t)n-8 && memcmp(b+n-4,"7777",4)==0);
  int s=8+wide(b+8);check(s>=18&&s+3<n);
  if(b[15]&128)s+=wide(b+s);
  check(s+7<=n);int d=s+wide(b+s);check(d>=s+7&&d+4<=n);
  if(b[17]!=101)continue;
  int wanted=0;for(int i=s+7;i+1<d;i+=2)if(b[i]==0xf3 && b[i+1]==0x33)wanted=1;
  if(!wanted)continue;
  check(b[7]==3&&!(b[s+6]&64));
  nb++;int end=d+wide(b+d),off=d+4;
  check(end<=n-4);
  for(int j=0;j<256*b[s+4]+b[s+5];j++){
   check(off+2<=end);int len=b[off]*256+b[off+1];check(len>=2&&off+len<=end);
   ptr=b+off;at=16;total=len*8;subset();off+=len;ns++;
  }
  check(end-off<=1);
 }
 fprintf(stderr,"%ld %ld %ld\n",nb,ns,nr);
 return ferror(stdin)||ferror(stdout)||nb==0;
}
