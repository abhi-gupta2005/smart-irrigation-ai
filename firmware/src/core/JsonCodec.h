// Minimal JSON writer and reader for the MQTT payloads.
//
// Why not ArduinoJson: the payloads are small and flat, this codec needs no heap, and it is
// unit-tested on the host together with the payload builders (tests/firmware_host).
#pragma once
#include <stddef.h>
#include <stdint.h>

namespace si {

/// Writes a JSON object into a caller-provided buffer. `ok()` turns false on overflow.
class JsonWriter {
public:
    JsonWriter(char* buffer, size_t capacity);
    void beginObject(const char* key = nullptr);
    void endObject();
    void addString(const char* key, const char* value);
    void addNumber(const char* key, double value, uint8_t decimals = 2);
    void addInt(const char* key, long long value);
    void addBool(const char* key, bool value);
    void addNull(const char* key);
    /// Number when `valid`, otherwise JSON null (faulty sensor).
    void addNumberOrNull(const char* key, double value, bool valid, uint8_t decimals = 2);
    bool ok() const { return ok_; }
    size_t length() const { return len_; }
    const char* c_str() const { return buf_; }

private:
    void put(char c);
    void puts(const char* s);
    void putEscaped(const char* s);
    void key(const char* k);
    char* buf_;
    size_t cap_;
    size_t len_ = 0;
    bool ok_ = true;
    bool needComma_ = false;
};

/// Read-only view of a JSON value inside the parsed text.
struct JsonSpan {
    const char* start = nullptr;
    size_t length = 0;
    bool found() const { return start != nullptr; }
};

/// Finds `key` among the members of the top-level object of `json` (length `len`).
/// Nested objects / arrays are skipped correctly. Returns the raw value text.
JsonSpan jsonFind(const char* json, size_t len, const char* key);

bool jsonGetString(const char* json, size_t len, const char* key, char* out, size_t outSize);
bool jsonGetNumber(const char* json, size_t len, const char* key, double* out);
bool jsonGetBool(const char* json, size_t len, const char* key, bool* out);
/// True when the text is one syntactically complete JSON object.
bool jsonIsObject(const char* json, size_t len);

}  // namespace si
