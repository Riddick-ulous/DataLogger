#include "reference_app.h"

static double sideslip_proxy(double yaw_rate, double unused) {
    (void)unused;
    return yaw_rate / 10.0;
}

REFERENCE_APP(0, dynamics, sideslip_proxy)
