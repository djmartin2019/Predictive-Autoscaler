#define _GNU_SOURCE
#include <string.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <time.h>

static double read_load1() {
    FILE *f = fopen("/proc/loadavg", "r");
    if (!f) return -1.0;
    double l1; fscanf(f, "%lf", &l1); fclose(f);
    return l1;
}

static double read_cpu_util() {
    // Crude CPU util over ~100ms window
    // Finds a line that starts with cpu which is a running counter of CPU time slices
    FILE *f = fopen("/proc/stat", "r");
    if (!f) return -1.0;
    char buf[256]; fgets(buf, sizeof buf, f); fclose(f);
    unsigned long long user,nice,sys,idle,iowait,irq,soft,steal,guest,guest_nice;
    sscanf(buf, "cpu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu",
           &user,&nice,&sys,&idle,&iowait,&irq,&soft,&steal,&guest,&guest_nice);
    unsigned long long idle1 = idle + iowait, non1 = user+nice+sys+irq+soft+steal;
    // Takes a snapshot of the counters and then sleeps for ~100ms
    struct timespec ts = {0, 100*1000000}; nanosleep(&ts, NULL);

    f = fopen("/proc/stat", "r"); if (!f) return -1.0;
    fgets(buf, sizeof buf, f); fclose(f);
    unsigned long long user2,nice2,sys2,idle2,iow2,irq2,soft2,steal2,guest2,guestn2;
    sscanf(buf, "cpu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu",
           &user2,&nice2,&sys2,&idle2,&iow2,&irq2,&soft2,&steal2,&guest2,&guestn2);
    unsigned long long idle2t = idle2 + iow2, non2 = user2+nice2+sys2+irq2+soft2+steal2;

    // Calculates the delta: how much time was spent working vs. idle in the last 100ms
    double dIdle = (double)(idle2t - idle1), dNon = (double)(non2 - non1);
    double util = (dNon / (dNon + dIdle + 1e-9)) * 100.0;
    return util;
}

static double read_mem_used_pct() {
    FILE *f = fopen("/proc/meminfo", "r"); if (!f) return -1.0;

    long memTotal=0, memAvail=0;
    char k[64];
    long v;
    char unit[16];

    while (fscanf(f, "%63s %ld %15s\n", k, &v, unit) == 3) {
        if (!strcmp(k, "MemTotal:")) memTotal = v;
        else if (!strcmp(k, "MemAvailable:")) memAvail = v;
    }

    fclose(f);

    if (memTotal == 0) return -1.0;

    return 100.0 * (1.0 - (double)memAvail / (double)memTotal);
}

int main() {
    setvbuf(stdout, NULL, _IOLBF, 0);
    while (1) {
        double l1 = read_load1();
        double cpu = read_cpu_util();
        double mem = read_mem_used_pct();

        struct timespec now; clock_gettime(CLOCK_REALTIME, &now);

        printf("{\"ts\": %ld, \"load1\": %.3f, \"cpu\": %.2f, \"mem\": %.2f}\n", now.tv_sec, l1, cpu, mem);

        struct timespec ts = {1, 0}; nanosleep(&ts, NULL);
    }
}
