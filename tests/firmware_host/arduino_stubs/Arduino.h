#pragma once
#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define ESP_ARDUINO_VERSION_MAJOR 2
#define HIGH 1
#define LOW 0
#define INPUT 0x01
#define OUTPUT 0x03
#define INPUT_PULLUP 0x05
#define RISING 0x01
#define IRAM_ATTR
#define F(x) (x)
#define portMAX_DELAY 0xffffffffUL
#define pdMS_TO_TICKS(ms) (ms)

typedef uint8_t byte;
typedef uint32_t TickType_t;
typedef void* SemaphoreHandle_t;
typedef void* TaskHandle_t;
typedef enum { ADC_0db, ADC_2_5db, ADC_6db, ADC_11db } adc_attenuation_t;

void pinMode(uint8_t pin, uint8_t mode);
void digitalWrite(uint8_t pin, uint8_t value);
int digitalRead(uint8_t pin);
int analogRead(uint8_t pin);
void analogSetPinAttenuation(uint8_t pin, adc_attenuation_t attenuation);
unsigned long millis();
void delay(uint32_t ms);
void delayMicroseconds(uint32_t us);
unsigned long pulseIn(uint8_t pin, uint8_t state, unsigned long timeout);
void attachInterrupt(uint8_t interrupt, void (*isr)(), int mode);
uint8_t digitalPinToInterrupt(uint8_t pin);
void noInterrupts();
void interrupts();
void configTime(long gmtOffset, int daylightOffset, const char* server1, const char* server2 = nullptr);

SemaphoreHandle_t xSemaphoreCreateRecursiveMutex();
int xSemaphoreTakeRecursive(SemaphoreHandle_t mutex, uint32_t ticks);
int xSemaphoreGiveRecursive(SemaphoreHandle_t mutex);
TickType_t xTaskGetTickCount();
void vTaskDelayUntil(TickType_t* previous, TickType_t increment);
int xTaskCreatePinnedToCore(void (*task)(void*), const char* name, uint32_t stack, void* arg, int priority,
                            TaskHandle_t* handle, int core);

class Print {
public:
    virtual ~Print() {}
    size_t printf(const char* format, ...) __attribute__((format(printf, 2, 3)));
    size_t println(const char* text = "");
    size_t print(const char* text);
};

class String {
public:
    String(const char* text = "");
    unsigned int length() const;
    void trim();
    bool operator==(const char* other) const;
    String& operator+=(char c);
    String& operator=(const char* text);
    bool endsWith(const char* suffix) const;
    bool startsWith(const char* prefix) const;
    String substring(unsigned int from) const;
    float toFloat() const;
    const char* c_str() const;
};

class HardwareSerial : public Print {
public:
    void begin(unsigned long baud);
    int available();
    int read();
};
extern HardwareSerial Serial;
