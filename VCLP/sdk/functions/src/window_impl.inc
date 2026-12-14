/* Private typed ring/tree implementation. */
#define CAT_(a,b) a##b
#define CAT(a,b) CAT_(a,b)
#define F(n) CAT(n,S)
#define MOV CAT(F(vclp_fn_moving_),_t)
#define MM CAT(F(vclp_fn_minmax_),_t)
#define NODE CAT(F(vclp_fn_minmax_node_),_t)
static int32_t F(moving_valid_)(const MOV *s)
{
    if (!s) return VCLP_FN_INVALID_ARGUMENT;
    int32_t rc=fl02_marker(s->initialized); if (rc) return rc;
    if (!s->buffer || !s->capacity || s->capacity>VCLP_FN_MAX_WINDOW || s->head>=s->capacity || s->count>s->capacity || (s->count<s->capacity && s->head!=s->count) || !isfinite(s->max_abs) || s->max_abs<=0) return VCLP_FN_DOMAIN;
    return VCLP_FN_OK;
}
vclp_fn_status_t F(vclp_fn_moving_init_)(MOV *s, T *buffer, size_t buffer_count, uint32_t capacity, double max_abs)
{
    if (!s || !buffer) return VCLP_FN_INVALID_ARGUMENT;
    if (!isfinite(max_abs)) return VCLP_FN_NONFINITE;
    if (!capacity || capacity>VCLP_FN_MAX_WINDOW || buffer_count<capacity || max_abs<=0) return VCLP_FN_DOMAIN;
    if (fl02_overlap(s,sizeof(*s),buffer,(size_t)capacity*sizeof(T))) return VCLP_FN_INVALID_ARGUMENT;
    /* All checks passed. Clear in-place to avoid a full-state stack temporary. */
    memset(s,0,sizeof(*s)); s->buffer=buffer; s->capacity=capacity; s->max_abs=max_abs; s->initialized=1;
    return VCLP_FN_OK;
}
vclp_fn_status_t F(vclp_fn_moving_reset_)(MOV *s)
{
    int32_t rc=F(moving_valid_)(s); if (rc) return rc;
    return F(vclp_fn_moving_init_)(s,s->buffer,s->capacity,s->capacity,s->max_abs);
}
vclp_fn_status_t F(vclp_fn_moving_step_)(MOV *s, T x)
{
    int32_t rc=F(moving_valid_)(s); if (rc) return rc;
    if (!isfinite(x)) return VCLP_FN_NONFINITE;
    double a=(double)x;
    if (fabs(a)>s->max_abs) return VCLP_FN_DOMAIN;
    double v=a/s->max_abs;
    /* Explicit envelope: a nonzero normalized square must be normal. */
    if (a!=0 && fabs(v)<sqrt(DBL_MIN)) return VCLP_FN_DOMAIN;
    unsigned add_index=moving_bin(v), remove_index=VCLP_FN_MOVING_BINS;
    vclp_fn_moving_bin_t next={0}, removed={0};
    if (add_index<VCLP_FN_MOVING_BINS) next=s->bins[add_index];
    if (s->count==s->capacity) {
        double old=(double)s->buffer[s->head]/s->max_abs;
        remove_index=moving_bin(old);
        if (remove_index<VCLP_FN_MOVING_BINS) {
            if (!s->bins[remove_index].count) return VCLP_FN_DOMAIN;
            if (remove_index==add_index) moving_remove(&next,old);
            else { removed=s->bins[remove_index]; moving_remove(&removed,old); }
        }
    }
    if (add_index<VCLP_FN_MOVING_BINS) moving_add(&next,v);
    if (!moving_bin_finite(&next) || !moving_bin_finite(&removed)) return VCLP_FN_OVERFLOW;
    /* Commit after all checks. Rebase at wrap in a fixed 32-bin pass. */
    if (remove_index<VCLP_FN_MOVING_BINS && remove_index!=add_index) s->bins[remove_index]=removed;
    if (add_index<VCLP_FN_MOVING_BINS) s->bins[add_index]=next;
    s->buffer[s->head]=x;
    if (s->count<s->capacity) ++s->count;
    if (++s->head==s->capacity) { s->head=0; moving_rebase(s->bins); }
    return VCLP_FN_OK;
}
vclp_fn_status_t F(vclp_fn_moving_get_)(const MOV *s, vclp_fn_moving_result_t *out)
{
    if (!s || !out || fl02_overlap(s,sizeof(*s),out,sizeof(*out))) return VCLP_FN_INVALID_ARGUMENT;
    int32_t rc=F(moving_valid_)(s); if (rc) return rc;
    if (fl02_overlap(s->buffer,(size_t)s->capacity*sizeof(T),out,sizeof(*out))) return VCLP_FN_INVALID_ARGUMENT;
    if (!s->count) return VCLP_FN_DOMAIN;
    vclp_fn_moving_result_t n={0}; n.count=s->count;
    vclp_fn_accumulator_t sum={0}, squares={0};
    for (unsigned i=0;i<VCLP_FN_MOVING_BINS;++i) {
        accumulate(&sum,s->bins[i].sum.sum); accumulate(&sum,s->bins[i].sum.correction);
        accumulate(&squares,s->bins[i].squares.sum); accumulate(&squares,s->bins[i].squares.correction);
    }
    n.mean=s->max_abs*clamp_unit(total(sum)/n.count);
    double energy=total(squares);
    n.rms=s->max_abs*clamp_energy(sqrt(energy<0?0:energy)/sqrt((double)n.count));
    if (!isfinite(n.mean) || !isfinite(n.rms)) return VCLP_FN_OVERFLOW;
    *out=n; return VCLP_FN_OK;
}
static int32_t F(minmax_valid_)(const MM *s)
{
    if (!s) return VCLP_FN_INVALID_ARGUMENT;
    int32_t rc=fl02_marker(s->initialized); if (rc) return rc;
    if (!s->tree || !s->capacity || s->capacity>VCLP_FN_MAX_WINDOW || s->leaves<s->capacity || s->leaves>VCLP_FN_MAX_WINDOW || (s->leaves&(s->leaves-1u)) || (s->leaves>1 && s->leaves/2u>=s->capacity) || s->head>=s->capacity || s->count>s->capacity || (s->count<s->capacity && s->head!=s->count)) return VCLP_FN_DOMAIN;
    return VCLP_FN_OK;
}
vclp_fn_status_t F(vclp_fn_minmax_init_)(MM *s, NODE *tree, size_t node_count, uint32_t capacity)
{
    if (!s || !tree) return VCLP_FN_INVALID_ARGUMENT;
    size_t need=vclp_fn_minmax_workspace_count(capacity);
    if (!need || node_count<need) return VCLP_FN_DOMAIN;
    if (fl02_overlap(s,sizeof(*s),tree,need*sizeof(NODE))) return VCLP_FN_INVALID_ARGUMENT;
    MM n={0}; n.tree=tree; n.capacity=capacity; n.leaves=(uint32_t)(need/2); n.initialized=1;
    for (size_t i=0;i<need;++i) { tree[i].minimum=(T)INFINITY; tree[i].maximum=(T)-INFINITY; }
    *s=n; return VCLP_FN_OK;
}
vclp_fn_status_t F(vclp_fn_minmax_reset_)(MM *s)
{
    int32_t rc=F(minmax_valid_)(s); if (rc) return rc;
    return F(vclp_fn_minmax_init_)(s,s->tree,(size_t)s->leaves*2u,s->capacity);
}
vclp_fn_status_t F(vclp_fn_minmax_step_)(MM *s, T x)
{
    int32_t rc=F(minmax_valid_)(s); if (rc) return rc;
    if (!isfinite(x)) return VCLP_FN_NONFINITE;
    uint32_t i=s->leaves+s->head;
    s->tree[i].minimum=x; s->tree[i].maximum=x;
    while (i>1u) {
        i/=2u; NODE a=s->tree[2u*i], b=s->tree[2u*i+1u];
        s->tree[i].minimum=a.minimum<b.minimum?a.minimum:b.minimum;
        s->tree[i].maximum=a.maximum>b.maximum?a.maximum:b.maximum;
    }
    if (s->count<s->capacity) ++s->count;
    if (++s->head==s->capacity) s->head=0;
    return VCLP_FN_OK;
}
vclp_fn_status_t F(vclp_fn_minmax_get_)(const MM *s, vclp_fn_minmax_result_t *out)
{
    if (!s || !out || fl02_overlap(s,sizeof(*s),out,sizeof(*out))) return VCLP_FN_INVALID_ARGUMENT;
    int32_t rc=F(minmax_valid_)(s); if (rc) return rc;
    if (fl02_overlap(s->tree,(size_t)s->leaves*2u*sizeof(NODE),out,sizeof(*out))) return VCLP_FN_INVALID_ARGUMENT;
    if (!s->count) return VCLP_FN_DOMAIN;
    vclp_fn_minmax_result_t n={0}; n.count=s->count; n.minimum=s->tree[1].minimum; n.maximum=s->tree[1].maximum;
    *out=n; return VCLP_FN_OK;
}
#undef NODE
#undef MM
#undef MOV
#undef F
#undef CAT
#undef CAT_
