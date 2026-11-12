# Arduino API stubs (host syntax check only)

These headers declare just enough of the Arduino-ESP32 core and of the libraries used by the firmware
(PubSubClient, DHT sensor library, BH1750, Preferences, WiFi, FreeRTOS) for `g++ -fsyntax-only` to
type-check the hardware-dependent firmware sources on a PC:

    tests/firmware_host/syntax_check.sh

The stubs were written from the libraries' documented interfaces. They catch syntax and type errors
in the firmware; they do **not** prove that the code links against a particular library version or
works on hardware. The real build is `pio run` in `firmware/`.
