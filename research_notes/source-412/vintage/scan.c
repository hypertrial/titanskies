#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int main(void){
 char *line=NULL,*x[329];size_t n=0;ssize_t len;long row=0,count=0,files=0,kept=0;int pos[4]={0};
 const char*names[]={"precipitation","precipitation_3_hour","precipitation_24_hour","precipitation_15_minute"};
 puts("station|utc|kind|amt|mc|qc|report|source|sid|file_no|row_no");
 while((len=getline(&line,&n,stdin))>0){
 int k=0;x[k++]=line;
 int quoted=0; for(char *p=line;*p;p++){ if(k>=324 && *p=='"'){quoted=!quoted;continue;} if(*p=='|' && !quoted){*p=0;if(k>=329){fprintf(stderr,"too many columns file=%ld row=%ld prefix=%.80s\n",files,row,x[0]);return 4;}x[k++]=p+1;}}
 if(quoted){fprintf(stderr,"unterminated REM file=%ld row=%ld\n",files,row);return 5;}
 if(k!=329){fprintf(stderr,"columns=%d file=%ld row=%ld prefix=%.80s\n",k,files,row,x[0]);return 3;}
 x[328][strcspn(x[328],"\r\n")]=0;
 if(!strcmp(x[0],"STATION")){for(int j=0;j<4;j++){int a=0;
 for(;a<324;a++)if(!strcmp(x[a],names[j]))break;
 if(a>=324||!strstr(x[a+4],"_Source_Code"))return 2;
 pos[j]=a;}files++;row=1;continue;}
 count++;row++;
 for(int j=0;j<4;j++){int a=pos[j];if(strcmp(x[a+4],"412"))continue;
 kept++;printf("%s|%s|%d",x[0],x[2],j);
 for(int b=a;b<a+6;b++)printf("|%s",x[b]);printf("|%ld|%ld\n",files,row);}
 }
 fprintf(stderr,"files %ld rows %ld kept %ld\n",files,count,kept);
 return (ferror(stdin)||ferror(stdout));
}
