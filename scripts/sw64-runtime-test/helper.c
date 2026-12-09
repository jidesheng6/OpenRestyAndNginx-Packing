#include <stdint.h>
static __thread volatile unsigned long thread_value;
unsigned long smoke_tls_roundtrip(unsigned long value) {
    thread_value = value;
    return thread_value;
}
