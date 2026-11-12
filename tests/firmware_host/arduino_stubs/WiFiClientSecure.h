#pragma once
#include "Arduino.h"
class Client { public: virtual ~Client() {} };
class WiFiClientSecure : public Client { public: void setCACert(const char* rootCA); };
