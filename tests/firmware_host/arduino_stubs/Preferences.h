#pragma once
#include "Arduino.h"
class Preferences {
public:
    bool begin(const char* name, bool readOnly = false);
    uint32_t getUInt(const char* key, uint32_t defaultValue = 0);
    size_t putUInt(const char* key, uint32_t value);
    int32_t getInt(const char* key, int32_t defaultValue = 0);
    size_t putInt(const char* key, int32_t value);
    float getFloat(const char* key, float defaultValue = 0);
    size_t putFloat(const char* key, float value);
    bool getBool(const char* key, bool defaultValue = false);
    size_t putBool(const char* key, bool value);
    uint8_t getUChar(const char* key, uint8_t defaultValue = 0);
    size_t putUChar(const char* key, uint8_t value);
    size_t getBytes(const char* key, void* buf, size_t maxLen);
    size_t putBytes(const char* key, const void* value, size_t len);
};
