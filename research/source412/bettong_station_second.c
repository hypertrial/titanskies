/* Independent bounded record reader for concatenated GHCNh station tables. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>
#include <stdint.h>
#define N 329
#define LIMIT (16U*1024U*1024U)
static char buf[LIMIT+1], *field[N], *headers[N];
static unsigned long long bytes, start, files, row, total, counts[N];
static int rem=-1, namecol=-1, station=-1, utc=-1, src[N], value[N], mc[N], qc[N], report[N], native[N], focus[N], groups;
static char sid[12];
static unsigned char input_block[65536];
static size_t input_pos, input_len;
static int lookahead = EOF;
static void fail(const char *s) { fprintf(stderr,"station reader: %s\n",s); exit(1); }
/* A pushed byte has not yet been counted by read_record.  fread may return
 * a short block on EOF or error; the caller checks ferror when exhausted. */
static int next_byte(void) {
 if(lookahead != EOF) { int c=lookahead; lookahead=EOF; return c; }
 if(input_pos == input_len) {
  input_len=fread(input_block,1,sizeof input_block,stdin); input_pos=0;
  if(!input_len) return EOF;
 }
 return input_block[input_pos++];
}
static void put_back(int c) {
 if(c==EOF || lookahead!=EOF) fail("input lookahead");
 lookahead=c;
}
static int suffix(const char *s,const char *tail) { size_t a=strlen(s),b=strlen(tail); return a>=b && !strcmp(s+a-b,tail); }
static int lookup(const char *s) { for(int i=0;i<N;i++) if(!strcmp(headers[i],s)) return i; fail("missing header"); return -1; }
static int read_record(void) {
 size_t used=0; int c, col=0, quoted=0, closed=0, escaped=0, first=1;
 start=bytes;
 while ((c=next_byte())!=EOF) {
  bytes++;
  if(c==0) fail("NUL");
  if(c=='\n' && quoted && col!=rem) fail("multiline non-REM field");
  if(c=='\n' && !quoted) { buf[used]=0; if(used && buf[used-1]=='\r') buf[--used]=0; return 1; }
  if(used==LIMIT) fail("record too long");
  if(first && c=='"') { if(col!=rem && col!=namecol) fail("unexpected quote"); quoted=1; first=0; buf[used++]=(char)c; continue; }
  if(quoted) {
   if(c=='|' && used>=8 && !memcmp(buf+used-7,"STATION",7) && buf[used-8]=='\n') fail("header inside unfinished remark");
   if(escaped) escaped=0;
   else if(c=='\\' && col==rem) escaped=1;
   else if(c=='"') { int d=next_byte(); if(d=='"') { bytes++; if(used+2>LIMIT) fail("record too long"); buf[used++]='"'; buf[used++]='"'; continue; } if(d!=EOF) put_back(d); quoted=0; closed=1; }
  } else {
   if(closed && c=='\r') { int d=next_byte(); if(d!='\n') fail("invalid quoted field"); put_back(d); }
   if(closed && c!='|' && c!='\r') fail("invalid quoted field");
   if(c=='"') fail("unexpected quote");
   if(c=='|') {col++; first=1; closed=0;} else first=0;
  }
  buf[used++]=(char)c;
 }
 if(ferror(stdin)) fail("input error");
 if(used || quoted) fail("unterminated record");
 return 0;
}
static void split(void) {
 int n=0, q=0, esc=0, col=0; field[n++]=buf;
 for(char *p=buf; *p; p++) {
  if(q) { if(esc) esc=0; else if(*p=='\\' && col==rem) esc=1; else if(*p=='"') {if(p[1]=='"') p++; else q=0;} }
  else if(*p=='"' && p==field[n-1]) q=1;
  else if(*p=='|') { *p=0; if(n==N) fail("field count"); field[n++]=p+1; col++; }
 }
 if(q || n!=N) fail("field count");
}
static void finish(unsigned long long end) { if(files && fprintf(stderr,"member\t%llu\t%llu\t%s\n",files,end-start,sid[0]?sid:"-")<0) fail("member output"); }
int main(int argc,char **argv) {
 if(argc!=2 || strcmp(argv[1],"--members")) fail("expected --members");
 unsigned long long member_start=0; puts("file_no|row_no|station|utc|variable|value_raw|mc|qc|report|native_id");
 while(read_record()) {
  unsigned long long record_start=start; split();
  if(!strcmp(field[0],"STATION")) {
   if(!files) {
    for(int i=0;i<N;i++) { for(int j=0;j<i;j++) if(!strcmp(field[i],field[j])) fail("duplicate header"); headers[i]=strdup(field[i]); if(!headers[i]) fail("allocation"); }
    station=lookup("STATION"); utc=lookup("DATE"); rem=lookup("REM");
    for(int i=0;i<N;i++) if(!strcmp(headers[i],"Station_name")) namecol=i;
    int seen=0;
    for(int i=0;i<N;i++) if(suffix(headers[i],"_Source_Code")) {
     char key[512]; size_t len=strlen(headers[i])-strlen("_Source_Code"); if(len>=sizeof(key)-32) fail("header too long"); memcpy(key,headers[i],len); key[len]=0;
     value[groups]=lookup(key); focus[groups]=!strcmp(key,"temperature")||!strcmp(key,"wind_speed")||!strcmp(key,"station_level_pressure"); seen+=focus[groups];
     strcat(key,"_Measurement_Code"); mc[groups]=lookup(key); key[len]=0; strcat(key,"_Quality_Code"); qc[groups]=lookup(key); key[len]=0; strcat(key,"_Report_Type"); report[groups]=lookup(key); key[len]=0; strcat(key,"_Source_Station_ID"); native[groups]=lookup(key); src[groups++]=i;
    }
    if(seen!=3) fail("missing focus");
   } else { for(int i=0;i<N;i++) if(strcmp(field[i],headers[i])) fail("header mismatch"); start=member_start; finish(record_start); }
   member_start=record_start; files++; row=1; sid[0]=0; continue;
  }
  if(!files) fail("missing header");
  if(strlen(field[station])!=11) fail("station identity");
  for(int i=0;i<11;i++) if(!isalnum((unsigned char)field[station][i]) && field[station][i]!='_' && field[station][i]!='-') fail("station identity");
  if(!sid[0]) memcpy(sid,field[station],12); else if(strcmp(sid,field[station])) fail("mixed stations");
  row++; total++;
  for(int g=0;g<groups;g++) if(!strcmp(field[src[g]],"412")) { counts[g]++; if(focus[g] && printf("%llu|%llu|%s|%s|%s|%s|%s|%s|%s|%s\n",files,row,field[station],field[utc],headers[value[g]],field[value[g]],field[mc[g]],field[qc[g]],field[report[g]],field[native[g]])<0) fail("output"); }
 }
 start=member_start; finish(bytes); if(!total || fflush(stdout) || ferror(stderr)) fail("empty or output error");
 fprintf(stderr,"files %llu rows %llu\n",files,total); for(int g=0;g<groups;g++) fprintf(stderr,"%s %llu\n",headers[src[g]],counts[g]);
 return ferror(stderr)!=0;
}
