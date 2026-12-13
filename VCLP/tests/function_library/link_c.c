#include "vclp/functions/math.h"
int main(void) {
    float corrected = 0;
    return vclp_fn_gain_offset_f32(3.f, 2.f, -1.f, &corrected) == VCLP_FN_OK && corrected == 5.f ? 0 : 1;
}
