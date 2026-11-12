#include "JsonCodec.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

namespace si {

// ------------------------------------------------------------------ writer
JsonWriter::JsonWriter(char* buffer, size_t capacity) : buf_(buffer), cap_(capacity) {
    if (cap_ > 0) buf_[0] = '\0';
    else ok_ = false;
}

void JsonWriter::put(char c) {
    if (!ok_) return;
    if (len_ + 1 >= cap_) { ok_ = false; return; }
    buf_[len_++] = c;
    buf_[len_] = '\0';
}

void JsonWriter::puts(const char* s) {
    while (*s) put(*s++);
}

void JsonWriter::putEscaped(const char* s) {
    put('"');
    for (; s && *s; ++s) {
        unsigned char c = static_cast<unsigned char>(*s);
        if (c == '"' || c == '\\') { put('\\'); put(static_cast<char>(c)); }
        else if (c == '\n') puts("\\n");
        else if (c == '\r') puts("\\r");
        else if (c == '\t') puts("\\t");
        else if (c < 0x20) { char tmp[8]; snprintf(tmp, sizeof(tmp), "\\u%04x", c); puts(tmp); }
        else put(static_cast<char>(c));
    }
    put('"');
}

void JsonWriter::key(const char* k) {
    if (needComma_) put(',');
    needComma_ = true;
    if (k) { putEscaped(k); put(':'); }
}

void JsonWriter::beginObject(const char* k) {
    key(k);
    put('{');
    needComma_ = false;
}

void JsonWriter::endObject() {
    put('}');
    needComma_ = true;
}

void JsonWriter::addString(const char* k, const char* value) {
    key(k);
    putEscaped(value ? value : "");
}

void JsonWriter::addNumber(const char* k, double value, uint8_t decimals) {
    if (isnan(value) || isinf(value)) { addNull(k); return; }
    key(k);
    char tmp[32];
    snprintf(tmp, sizeof(tmp), "%.*f", static_cast<int>(decimals), value);
    puts(tmp);
}

void JsonWriter::addInt(const char* k, long long value) {
    key(k);
    char tmp[24];
    snprintf(tmp, sizeof(tmp), "%lld", value);
    puts(tmp);
}

void JsonWriter::addBool(const char* k, bool value) {
    key(k);
    puts(value ? "true" : "false");
}

void JsonWriter::addNull(const char* k) {
    key(k);
    puts("null");
}

void JsonWriter::addNumberOrNull(const char* k, double value, bool valid, uint8_t decimals) {
    if (valid) addNumber(k, value, decimals);
    else addNull(k);
}

// ------------------------------------------------------------------ reader
namespace {

struct Cursor {
    const char* p;
    const char* end;
    bool atEnd() const { return p >= end; }
    void skipWs() { while (p < end && (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r')) ++p; }
};

// Advances past a string token (cursor on the opening quote). False on malformed input.
bool skipString(Cursor& c) {
    if (c.atEnd() || *c.p != '"') return false;
    ++c.p;
    while (!c.atEnd()) {
        if (*c.p == '\\') { c.p += 2; continue; }
        if (*c.p == '"') { ++c.p; return true; }
        ++c.p;
    }
    return false;
}

// Advances past any JSON value. False on malformed input.
bool skipValue(Cursor& c) {
    c.skipWs();
    if (c.atEnd()) return false;
    char ch = *c.p;
    if (ch == '"') return skipString(c);
    if (ch == '{' || ch == '[') {
        int depth = 0;
        while (!c.atEnd()) {
            char x = *c.p;
            if (x == '"') { if (!skipString(c)) return false; continue; }
            if (x == '{' || x == '[') ++depth;
            if (x == '}' || x == ']') { --depth; ++c.p; if (depth == 0) return true; continue; }
            ++c.p;
        }
        return false;
    }
    const char* start = c.p;  // number / true / false / null
    while (!c.atEnd() && *c.p != ',' && *c.p != '}' && *c.p != ']' && *c.p != ' ' && *c.p != '\n' &&
           *c.p != '\r' && *c.p != '\t') ++c.p;
    return c.p > start;
}

}  // namespace

JsonSpan jsonFind(const char* json, size_t len, const char* key) {
    JsonSpan none;
    if (!json || !key) return none;
    Cursor c{json, json + len};
    c.skipWs();
    if (c.atEnd() || *c.p != '{') return none;
    ++c.p;
    size_t keyLen = strlen(key);
    while (true) {
        c.skipWs();
        if (c.atEnd()) return none;
        if (*c.p == '}') return none;
        if (*c.p == ',') { ++c.p; continue; }
        const char* keyStart = c.p + 1;
        if (!skipString(c)) return none;
        size_t thisLen = static_cast<size_t>((c.p - 1) - keyStart);
        c.skipWs();
        if (c.atEnd() || *c.p != ':') return none;
        ++c.p;
        c.skipWs();
        const char* valueStart = c.p;
        if (!skipValue(c)) return none;
        if (thisLen == keyLen && memcmp(keyStart, key, keyLen) == 0) {
            JsonSpan span;
            span.start = valueStart;
            span.length = static_cast<size_t>(c.p - valueStart);
            return span;
        }
    }
}

bool jsonGetString(const char* json, size_t len, const char* key, char* out, size_t outSize) {
    JsonSpan v = jsonFind(json, len, key);
    if (!v.found() || v.length < 2 || v.start[0] != '"' || outSize == 0) return false;
    size_t n = 0;
    for (size_t i = 1; i + 1 < v.length; ++i) {
        char ch = v.start[i];
        if (ch == '\\' && i + 2 < v.length) {
            char e = v.start[++i];
            ch = (e == 'n') ? '\n' : (e == 't') ? '\t' : (e == 'r') ? '\r' : e;
        }
        if (n + 1 >= outSize) return false;  // would not fit: reject rather than truncate an id
        out[n++] = ch;
    }
    out[n] = '\0';
    return true;
}

bool jsonGetNumber(const char* json, size_t len, const char* key, double* out) {
    JsonSpan v = jsonFind(json, len, key);
    if (!v.found() || v.length == 0 || v.length >= 32) return false;
    char first = v.start[0];
    if (!(first == '-' || (first >= '0' && first <= '9'))) return false;
    char tmp[32];
    memcpy(tmp, v.start, v.length);
    tmp[v.length] = '\0';
    char* endPtr = nullptr;
    double value = strtod(tmp, &endPtr);
    if (endPtr == tmp || *endPtr != '\0' || isnan(value) || isinf(value)) return false;
    *out = value;
    return true;
}

bool jsonGetBool(const char* json, size_t len, const char* key, bool* out) {
    JsonSpan v = jsonFind(json, len, key);
    if (!v.found()) return false;
    if (v.length == 4 && memcmp(v.start, "true", 4) == 0) { *out = true; return true; }
    if (v.length == 5 && memcmp(v.start, "false", 5) == 0) { *out = false; return true; }
    return false;
}

bool jsonIsObject(const char* json, size_t len) {
    if (!json) return false;
    Cursor c{json, json + len};
    c.skipWs();
    if (c.atEnd() || *c.p != '{') return false;
    if (!skipValue(c)) return false;
    c.skipWs();
    return c.atEnd();
}

}  // namespace si
