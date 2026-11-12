// Tiny assertion helpers for the host-side firmware tests (no external test framework needed).
#pragma once
#include <cmath>
#include <cstdio>
#include <cstring>

static int g_checks = 0;
static int g_failures = 0;

#define CHECK(cond)                                                                             \
    do {                                                                                        \
        ++g_checks;                                                                             \
        if (!(cond)) { ++g_failures; std::printf("  FAIL %s:%d  %s\n", __FILE__, __LINE__, #cond); } \
    } while (0)

#define CHECK_NEAR(a, b, tol)                                                                   \
    do {                                                                                        \
        ++g_checks;                                                                             \
        double _a = (a), _b = (b);                                                              \
        if (std::fabs(_a - _b) > (tol)) {                                                       \
            ++g_failures;                                                                       \
            std::printf("  FAIL %s:%d  %s = %g, expected %g\n", __FILE__, __LINE__, #a, _a, _b); \
        }                                                                                       \
    } while (0)

#define CHECK_STR(a, b)                                                                         \
    do {                                                                                        \
        ++g_checks;                                                                             \
        if (std::strcmp((a), (b)) != 0) {                                                       \
            ++g_failures;                                                                       \
            std::printf("  FAIL %s:%d  \"%s\" != \"%s\"\n", __FILE__, __LINE__, (a), (b));     \
        }                                                                                       \
    } while (0)

#define RUN(test)                                                                               \
    do { std::printf("%s\n", #test); test(); } while (0)

inline int summary(const char* suite) {
    std::printf("%s: %d checks, %d failures\n", suite, g_checks, g_failures);
    return g_failures == 0 ? 0 : 1;
}
