// Stream concatenated GHCNh PSV tables. Count every source column and retain
// raw comparison fields with their original file and line coordinates.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int main(void) {
    char *line=NULL, *x[329], *header[329]={0};
    long files=0, row=0, total=0, count[329]={0};
    size_t cap=0;
    int ids[329], n=0, focus[3]={0};
    puts("file_no|row_no|station|utc|variable|value_raw|mc|qc|report|native_id");
    while (getline(&line,&cap,stdin)>=0) {
        char *p=line;
        for(int i=0;i<329;i++) if(!(x[i]=strsep(&p,"|"))) return 2;
        // REM can contain quoted pipes in older releases. Rejoin only
        // inside its quoted value, leaving every other delimiter intact.
        if(p) {
            if (x[323][0]!='"') return 3;
            for(int i=324;i<329;i++) x[i][-1]='|';
            p[-1]='|';
            p=x[323]+1;
            while(*p) {
                if(*p++!='"') continue;
                if(*p!='"') break;
                p++;
            }
            if(*p!='|') return 3;
            *p++=0;
            for(int i=324;i<329;i++) if(!(x[i]=strsep(&p,"|"))) return 3;
            if(p) return 3;
        }
        x[328][strcspn(x[328],"\r\n")]=0;
        if(!strcmp(x[0],"STATION")) {
            for(int i=0;i<329;i++) {
                if(files) { if(strcmp(header[i],x[i])) return 4; continue; }
                header[i]=strdup(x[i]);
                if(i<4 || !strstr(x[i],"_Source_Code")) continue;
                ids[n++]=i;
                const char *names[]={"temperature","wind_speed","station_level_pressure"};
                for(int j=0;j<3;j++) if(!strcmp(x[i-4],names[j])) focus[j]=i;
            }
            if(!focus[0] || !focus[1] || !focus[2]) return 5;
            files++; row=1; continue;
        }
        if(!files) return 6;
        row++; total++;
        for(int j=0;j<n;j++) {
            int i=ids[j];
            if(strcmp(x[i],"412")) continue;
            count[i]++;
#ifdef ALL_MEASUREMENTS
            if(strcmp(header[i-4],"REM"))
#else
            if(i==focus[0] || i==focus[1] || i==focus[2])
#endif
                printf("%ld|%ld|%s|%s|%s|%s|%s|%s|%s|%s\n",files,row,x[0],x[2],header[i-4],x[i-4],x[i-3],x[i-2],x[i-1],x[i+1]);
        }
    }
    fprintf(stderr,"files %ld rows %ld\n",files,total);
    for(int j=0;j<n;j++) fprintf(stderr,"%s %ld\n",header[ids[j]],count[ids[j]]);
    return !total || ferror(stdin) || fflush(stdout) || ferror(stderr);
}
