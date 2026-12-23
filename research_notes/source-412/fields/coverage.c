/* Stream the concatenated PSV archive. Track the newest date and source
   co-occurrence, without assuming that each station has a complete day. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int main(int argc, char **argv) {
    int dates_only = argc == 2 && !strcmp(argv[1], "--dates-only");
    if (argc != 1 && !dates_only) return 1;
    char *line = NULL, *columns[329], last[11] = "";
    size_t size = 0;
    long files = 0, rows = 0, rain = 0, target = 0, paired[3] = {0};
    const char *names[] = {"temperature", "wind_speed", "station_level_pressure",
        "precipitation", "precipitation_3_hour", "precipitation_24_hour",
        "precipitation_15_minute"};
    int idx[7] = {0};
    while (getline(&line, &size, stdin) >= 0) {
        char *p = line;
        if (dates_only && strncmp(line, "STATION|", 8)) {
            if (!files || !(p = strchr(p, '|')) || !(p = strchr(p + 1, '|'))) return 5;
            ++p;
            if (strlen(p) < 10) return 5;
            if (strncmp(p, "2026-12-21", 10)) {
                if (strncmp(p, last, 10) > 0) memcpy(last, p, 10);
                ++rows;
                continue;
            }
            p = line;
        }
        for (int i = 0; i < 329; ++i) {
            columns[i] = strsep(&p, "|");
            if (!columns[i]) return 2;
        }
        if (p) return 3;
        if (!strcmp(columns[0], "STATION")) {
            for (int j = 0; j < 7; ++j) {
                char name[80];
                snprintf(name, sizeof name, "%s_Source_Code", names[j]);
                int i = 0;
                while (i < 329 && strcmp(columns[i], name)) ++i;
                if (i == 329) return 4;
                idx[j] = i;
            }
            ++files;
            continue;
        }
        if (!files || strlen(columns[2]) < 10) return 5;
        ++rows;
        if (strncmp(columns[2], last, 10) > 0) memcpy(last, columns[2], 10);
        int fields = 0;
        for (int j = 3; j < 7; ++j) fields += !strcmp(columns[idx[j]], "412");
        if (!fields) continue;
        if (!strncmp(columns[2], "2026-12-21", 10)) target += fields;
        ++rain;
        for (int j = 0; j < 3; ++j) paired[j] += !strcmp(columns[idx[j]], "412");
    }
    free(line);
    if (ferror(stdin) || !rows) return 6;
    printf("files %ld rows %ld latest %s target_fields %ld rainfall_rows %ld\n",
           files, rows, last, target, rain);
    for (int j = 0; j < 3; ++j) printf("%s %ld\n", names[j], paired[j]);
    return ferror(stdout);
}
