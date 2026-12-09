#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <inttypes.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/mman.h>
#include <sys/epoll.h>

static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static unsigned long count;
static unsigned long (*tls_roundtrip)(unsigned long);
static void fail(const char *reason) { fprintf(stderr, "FAIL: %s\n", reason); exit(1); }
static void *worker(void *arg) {
    unsigned long id = (unsigned long)(uintptr_t)arg;
    for (int i=0;i<10000;i++) {
        if (tls_roundtrip(id) != id) return (void *)1;
        if (pthread_mutex_lock(&lock)) return (void *)1;
        count++;
        if (pthread_mutex_unlock(&lock)) return (void *)1;
    }
    return NULL;
}
int main(int argc, char **argv) {
    if (argc==2 && strcmp(argv[1],"--version")==0) {
        puts("sw64-toolchain-smoke 0.1.0; compiler GCC " __VERSION__); return 0;
    }
    if (sizeof(void *) != 8 || sizeof(long) != 8) fail("unexpected ABI sizes");
    uint32_t endian=1;
    if (*(unsigned char *)&endian!=1) fail("unexpected byte order");
    volatile unsigned long numerator=UINT64_C(0xfedcba9876543210), divisor=97;
    unsigned long q=numerator/divisor,r=numerator%divisor;
    if (q!=UINT64_C(189327407675186234) || r!=22) fail("64-bit unsigned division/remainder");
    volatile long sn=-1234567890123456789L, sd=97;
    if (sn/sd!=-12727504021891307L || sn%sd!=-10L) fail("signed division/remainder");
    volatile __uint128_t wide=((__uint128_t)UINT64_C(0xfedcba9876543210)<<64)|UINT64_C(0x123456789abcdef0);
    volatile __uint128_t wd=97;
    __uint128_t wq=wide/wd, wr=wide%wd;
    if ((uint64_t)(wq>>64)!=UINT64_C(189327407675186234) || (uint64_t)wq!=UINT64_C(4197321011227566246) || wr!=10) fail("128-bit libgcc division/remainder");
    puts("PASS: ABI, byte order, integer division and libgcc");
    volatile long atomic_value=0;
    if (!__sync_bool_compare_and_swap(&atomic_value,0,1)) fail("atomic CAS");
    if (__sync_fetch_and_add(&atomic_value,1)!=1 || atomic_value!=2) fail("atomic fetch-add");
    __sync_synchronize();
    void *mapped=mmap(NULL,4096,PROT_READ|PROT_WRITE,MAP_ANON|MAP_SHARED,-1,0);
    if (mapped==MAP_FAILED) fail("mmap shared anonymous");
    *(volatile long *)mapped=123;
    if (*(volatile long *)mapped!=123 || munmap(mapped,4096)) fail("mapped memory access");
    int epfd=epoll_create1(EPOLL_CLOEXEC);
    if (epfd==-1 || close(epfd)) fail("epoll_create1");
    puts("PASS: atomic operations, shared mmap and epoll");
    void *lib=dlopen("libsw64-smoke.so", RTLD_NOW|RTLD_LOCAL);
    if (!lib) { fprintf(stderr,"dlopen: %s\n",dlerror()); return 1; }
    *(void **)(&tls_roundtrip)=dlsym(lib,"smoke_tls_roundtrip");
    if (!tls_roundtrip) fail("dlsym");
    pthread_t threads[4];
    for (uintptr_t i=0;i<4;i++) if (pthread_create(&threads[i],NULL,worker,(void *)(i+1))) fail("pthread_create");
    for (int i=0;i<4;i++) { void *value=NULL; if (pthread_join(threads[i],&value)||value) fail("thread/TLS/mutex check"); }
    if (count!=40000) fail("shared thread counter");
    if (dlclose(lib)) fail("dlclose");
    puts("PASS: shared library, dlopen/dlsym, TLS, pthread and mutex");
    FILE *file=tmpfile();
    if (!file) fail("tmpfile");
    const char data[]="sw64-rpm-validation\n";
    if (fwrite(data,1,sizeof(data),file)!=sizeof(data)||fflush(file)) fail("file write");
    rewind(file); char readback[sizeof(data)];
    if (fread(readback,1,sizeof(readback),file)!=sizeof(readback)||memcmp(data,readback,sizeof(data))) fail("file read");
    fclose(file);
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC,&ts)) fail("clock_gettime");
    puts("PASS: file I/O and monotonic clock");
    puts("ALL CHECKS PASSED");
    return 0;
}
