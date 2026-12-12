/* Private typed template; include only from functions.c. */
#define FN_CAT_(a,b) a##b
#define FN_CAT(a,b) FN_CAT_(a,b)
#define FN(name) FN_CAT(name,FN_SUFFIX)
#define ST FN(vclp_fn_hysteresis_)
#define HSTATE FN_CAT(ST,_t)
#define C(x) ((FN_T)(x))
#define CHECK_OUT() do { if (out == NULL) return VCLP_FN_INVALID_ARGUMENT; } while (0)
#define FINITE(x) isfinite(x)
#define STORE(v) do { FN_T result_ = (v); if (!FINITE(result_)) return VCLP_FN_OVERFLOW; *out = result_; return VCLP_FN_OK; } while (0)

/* Caller has already validated t and both endpoints. A convex combination
 * never needs an unrepresentable result; avoid b-a when signs differ. */
static FN_T FN(lerp_core_)(FN_T a, FN_T b, FN_T t)
{
    if (t == C(0) || a == b) return a;
    if (t == C(1)) return b;
    FN_T r;
    if ((a < C(0) && b > C(0)) || (a > C(0) && b < C(0))) {
        r = (C(1) - t) * a + t * b;
    } else {
        FN_T delta = b - a;
        r = t <= C(0.5) ? a + t * delta : b - (C(1) - t) * delta;
    }
    /* Rounding at a large endpoint must not escape the convex hull. */
    FN_T lo = a < b ? a : b, hi = a > b ? a : b;
    return r < lo ? lo : (r > hi ? hi : r);
}

vclp_fn_status_t FN(vclp_fn_clamp_)(FN_T x, FN_T lo, FN_T hi, FN_T *out)
{
    CHECK_OUT();
    if (!FINITE(x) || !FINITE(lo) || !FINITE(hi)) return VCLP_FN_NONFINITE;
    if (lo > hi) return VCLP_FN_DOMAIN;
    *out = x < lo ? lo : (x > hi ? hi : x);
    return VCLP_FN_OK;
}

vclp_fn_status_t FN(vclp_fn_lerp_)(FN_T a, FN_T b, FN_T t, FN_T *out)
{
    CHECK_OUT();
    if (!FINITE(a) || !FINITE(b) || !FINITE(t)) return VCLP_FN_NONFINITE;
    if (t < C(0) || t > C(1)) return VCLP_FN_DOMAIN;
    STORE(FN(lerp_core_)(a,b,t));
}

vclp_fn_status_t FN(vclp_fn_bilerp_)(FN_T z00, FN_T z10, FN_T z01, FN_T z11, FN_T tx, FN_T ty, FN_T *out)
{
    CHECK_OUT();
    if (!FINITE(z00) || !FINITE(z10) || !FINITE(z01) || !FINITE(z11) || !FINITE(tx) || !FINITE(ty)) return VCLP_FN_NONFINITE;
    if (tx < C(0) || tx > C(1) || ty < C(0) || ty > C(1)) return VCLP_FN_DOMAIN;
    FN_T a = FN(lerp_core_)(z00,z10,tx);
    FN_T b = FN(lerp_core_)(z01,z11,tx);
    STORE(FN(lerp_core_)(a,b,ty));
}

vclp_fn_status_t FN(vclp_fn_normalize_)(FN_T x, FN_T lo, FN_T hi, vclp_fn_range_policy_t policy, FN_T *out)
{
    CHECK_OUT();
    if (!FINITE(x) || !FINITE(lo) || !FINITE(hi)) return VCLP_FN_NONFINITE;
    if (lo >= hi || (policy != VCLP_FN_REJECT && policy != VCLP_FN_CLAMP)) return VCLP_FN_DOMAIN;
    if (x < lo || x > hi) {
        if (policy == VCLP_FN_REJECT) return VCLP_FN_DOMAIN;
        *out = x < lo ? C(0) : C(1);
        return VCLP_FN_OK;
    }
    if (x == lo) { *out = C(0); return VCLP_FN_OK; }
    if (x == hi) { *out = C(1); return VCLP_FN_OK; }
    FN_T n, d;
    /* Scale opposite-sign ranges when their span might overflow. Scaling
     * at half-max (rather than a rounded MAX+lo comparison) is conservative. */
    if (lo < C(0) && hi > C(0) && (lo < -FN_MAX/C(2) || hi > FN_MAX/C(2))) {
        n = x*C(0.5) - lo*C(0.5);
        d = hi*C(0.5) - lo*C(0.5);
    } else {
        n = x - lo;
        d = hi - lo;
    }
    STORE(n/d);
}

vclp_fn_status_t FN(vclp_fn_map_)(FN_T x, FN_T in_lo, FN_T in_hi, FN_T out_lo, FN_T out_hi, vclp_fn_range_policy_t policy, FN_T *out)
{
    CHECK_OUT();
    if (!FINITE(out_lo) || !FINITE(out_hi)) return VCLP_FN_NONFINITE;
    FN_T t;
    vclp_fn_status_t status = FN(vclp_fn_normalize_)(x,in_lo,in_hi,policy,&t);
    if (status != VCLP_FN_OK) return status;
    STORE(FN(lerp_core_)(out_lo,out_hi,t));
}

vclp_fn_status_t FN(vclp_fn_deadband_)(FN_T x, FN_T half_width, FN_T *out)
{
    CHECK_OUT();
    if (!FINITE(x) || !FINITE(half_width)) return VCLP_FN_NONFINITE;
    if (half_width < C(0)) return VCLP_FN_DOMAIN;
    *out = x > half_width ? x-half_width : (x < -half_width ? x+half_width : C(0));
    return VCLP_FN_OK;
}

vclp_fn_status_t FN(vclp_fn_safe_div_)(FN_T numerator, FN_T denominator, FN_T min_abs_denominator, FN_T *out)
{
    CHECK_OUT();
    if (!FINITE(numerator) || !FINITE(denominator) || !FINITE(min_abs_denominator)) return VCLP_FN_NONFINITE;
    if (min_abs_denominator < C(0) || denominator == C(0) || FN_ABS(denominator) < min_abs_denominator) return VCLP_FN_DOMAIN;
    STORE(numerator/denominator);
}

static vclp_fn_status_t FN(wrap_core_)(FN_T angle, FN_T half, FN_T *out)
{
    CHECK_OUT();
    if (!FINITE(angle)) return VCLP_FN_NONFINITE;
    FN_T period = half*C(2);
    FN_T r = FN_MOD(angle,period);
    if (r >= half) r -= period;
    else if (r < -half) r += period;
    /* A rounded addition at the half-open boundary must stay in range. */
    if (r >= half) r = -half;
    STORE(r == C(0) ? C(0) : r);
}

vclp_fn_status_t FN(vclp_fn_wrap_rad_)(FN_T angle, FN_T *out) { return FN(wrap_core_)(angle,FN_PI,out); }
vclp_fn_status_t FN(vclp_fn_wrap_deg_)(FN_T angle, FN_T *out) { return FN(wrap_core_)(angle,C(180),out); }

vclp_fn_status_t FN(vclp_fn_gain_offset_)(FN_T x, FN_T gain, FN_T offset, FN_T *out)
{
    CHECK_OUT();
    if (!FINITE(x) || !FINITE(gain) || !FINITE(offset)) return VCLP_FN_NONFINITE;
    /* Deliberately two roundings, with a checked intermediate. Not fma. */
    FN_T product = x*gain;
    if (!FINITE(product)) return VCLP_FN_OVERFLOW;
    STORE(product+offset);
}

static vclp_fn_status_t FN(hyst_valid_)(const HSTATE *state)
{
    if (state == NULL) return VCLP_FN_INVALID_ARGUMENT;
    if (state->initialized == 0) return VCLP_FN_NOT_INITIALIZED;
    if (state->initialized != 1 || state->value > 1) return VCLP_FN_DOMAIN;
    if (!FINITE(state->lower) || !FINITE(state->upper)) return VCLP_FN_NONFINITE;
    return state->lower < state->upper ? VCLP_FN_OK : VCLP_FN_DOMAIN;
}

/* Object-byte pointer equality, not ordering of unrelated pointers.
 * Fixed bounded loops. The caller must supply valid aligned objects. */
static int FN(hyst_overlap_)(const HSTATE *state, const uint32_t *out)
{
    const unsigned char *a = (const unsigned char *)state;
    const unsigned char *b = (const unsigned char *)out;
    for (size_t i = 0; i < sizeof(*state); ++i) if (a+i == b) return 1;
    for (size_t i = 0; i < sizeof(*out); ++i) if (b+i == a) return 1;
    return 0;
}

vclp_fn_status_t FN(vclp_fn_hysteresis_init_)(HSTATE *state, FN_T lower, FN_T upper, uint32_t initial_value)
{
    if (state == NULL) return VCLP_FN_INVALID_ARGUMENT;
    if (!FINITE(lower) || !FINITE(upper)) return VCLP_FN_NONFINITE;
    if (lower >= upper || initial_value > 1) return VCLP_FN_DOMAIN;
    state->lower = lower; state->upper = upper;
    state->value = initial_value; state->initialized = 1;
    return VCLP_FN_OK;
}

vclp_fn_status_t FN(vclp_fn_hysteresis_reset_)(HSTATE *state, uint32_t initial_value)
{
    vclp_fn_status_t status = FN(hyst_valid_)(state);
    if (status != VCLP_FN_OK) return status;
    if (initial_value > 1) return VCLP_FN_DOMAIN;
    state->value = initial_value;
    return VCLP_FN_OK;
}

vclp_fn_status_t FN(vclp_fn_hysteresis_step_)(HSTATE *state, FN_T x, uint32_t *out)
{
    if (state == NULL || out == NULL || FN(hyst_overlap_)(state,out)) return VCLP_FN_INVALID_ARGUMENT;
    vclp_fn_status_t status = FN(hyst_valid_)(state);
    if (status != VCLP_FN_OK) return status;
    if (!FINITE(x)) return VCLP_FN_NONFINITE;
    uint32_t v = x >= state->upper ? 1u : (x <= state->lower ? 0u : state->value);
    state->value = v; *out = v;
    return VCLP_FN_OK;
}

#undef STORE
#undef FINITE
#undef CHECK_OUT
#undef C
#undef HSTATE
#undef ST
#undef FN
#undef FN_CAT
#undef FN_CAT_
