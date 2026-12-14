#include "reference_app.h"

static double cooling_proxy(double temperature, double unused) {
    (void)unused;
    return fmin(1.0, fmax(0.0, (temperature - 300.0) / 40.0));
}

REFERENCE_APP(2, thermal, cooling_proxy)
