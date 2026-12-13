#include "reference_app.h"

static double limit_proxy(double wheel_speed, double cooling) {
    return fmax(0.0, wheel_speed * 2.0 - cooling * 10.0);
}

REFERENCE_APP(1, traction, limit_proxy)
