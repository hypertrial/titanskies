#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int main(void){
 char *line=NULL,*x[329];size_t n=0;ssize_t len;long row=0,count=0,files=0,kept=0;int pos[4]={0};
 const char*names[]={"precipitation","precipitation_3_hour","precipitation_24_hour","precipitation_15_minute"};
 puts("station|utc|kind|amt|mc|qc|report|source|sid|file_no|row_no");
 while((len=getline(&line,&n,stdin))>0){
 int k=0;x[k++]=line;
 for(char *p=line;*p;p++)if(*p=='|'){*p=0;if(k>=329)return 4;x[k++]=p+1;}
 if(k!=329)return 3;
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
 return (files!=12581||count!=202167985||kept!=9785686||ferror(stdin)||ferror(stdout));
}
