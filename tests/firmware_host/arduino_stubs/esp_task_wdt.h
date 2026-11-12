#pragma once
#include <stdint.h>
int esp_task_wdt_init(uint32_t timeoutSeconds, bool panic);
int esp_task_wdt_add(void* task);
int esp_task_wdt_reset();
