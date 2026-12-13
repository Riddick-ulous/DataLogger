#include "reference_app.h"

static double power_proxy(double voltage, double sideslip) {
    return fmax(0.0, voltage * 4.0 - fabs(sideslip) * 100.0);
}

REFERENCE_APP(3, energy, power_proxy)
