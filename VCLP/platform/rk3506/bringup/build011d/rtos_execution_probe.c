/* SN00-only diagnostic exchange. Bootstrap ABI unchanged. The reserved
 * uncached bootstrap window is cleared by the existing full-SoC reset.
 * Core0 owns request; Core1 owns phase and result. No physical CAN TX.
 * Never use this mailbox as production IPC or deployment state. */
#define D03_REQUEST 0x44303341U
#define D03_STACK_BYTES (16U * 1024U)
#define D03_IDLE 0U
#define D03_STARTING 1U
#define D03_RUNNING 2U
#define D03_PASS 3U
#define D03_FAIL 4U
struct d03_mailbox {
    uint32_t request, phase, result, stack_bytes;
    uint32_t heap_total, heap_before, heap_after, heap_peak;
    uint32_t elapsed_ticks;
};
#define D03 ((volatile struct d03_mailbox *)(uintptr_t)(VCLP_SHARED_BASE+0x1a00U))
#if VCLP_CORE_ID == 1
static struct rt_thread d03_thread;
static uint8_t d03_stack[D03_STACK_BYTES] __attribute__((aligned(16)));
static unsigned d03_attempted;
static void d03_finish(uint32_t phase, uint32_t result)
{
    D03->result=result;
    vclp_dmb(); D03->phase=phase; vclp_dsb();
}
static void d03_worker(void *arg)
{
    rt_size_t total=0, used=0, peak=0;
    (void)arg;
    if (rt_thread_self()!=&d03_thread || rt_interrupt_get_nest()) {
        d03_finish(D03_FAIL, 0x1003U); return;
    }
    rt_memory_info(&total,&used,&peak);
    D03->heap_total=(uint32_t)total;
    D03->heap_before=(uint32_t)used;
    D03->stack_bytes=sizeof(d03_stack);
    vclp_dmb(); D03->phase=D03_RUNNING; vclp_dsb();
    const uint64_t start=ipc_counter();
    const int rc=vclp_011d_link_probe();
    const uint64_t elapsed=ipc_counter()-start;
    rt_memory_info(&total,&used,&peak);
    D03->heap_after=(uint32_t)used;
    D03->heap_peak=(uint32_t)peak;
    D03->elapsed_ticks=elapsed>UINT32_MAX?UINT32_MAX:(uint32_t)elapsed;
    d03_finish(rc==0?D03_PASS:D03_FAIL,(uint32_t)rc);
}
static void d03_poll(void)
{
    if(d03_attempted || D03->request!=D03_REQUEST) return;
    vclp_dmb();
    if(SG_RESULTS[1].reserved!=2U || SG_RESULTS[0].reserved!=2U) return;
    d03_attempted=1U;
    D03->stack_bytes=sizeof(d03_stack);
    vclp_dmb(); D03->phase=D03_STARTING; vclp_dsb();
    if(rt_thread_init(&d03_thread,"vclp03",d03_worker,RT_NULL,d03_stack,
                      sizeof(d03_stack),12,5)!=RT_EOK) {
        d03_finish(D03_FAIL,0x1001U); return;
    }
    if(rt_thread_startup(&d03_thread)!=RT_EOK) d03_finish(D03_FAIL,0x1002U);
}
#elif VCLP_CORE_ID == 0
static unsigned d03_requested;
static uint32_t d03_last_phase=UINT32_MAX;
static uint64_t d03_last_log;
static void d03_report(uint64_t now)
{
    if(!mg_ready || mg_role!=1U || nb2_be(mg_ho+16)!=1U || mg_reboot || mg_fatal) return;
    if(!d03_requested) {
        uint32_t h[3],e[3];
        if(prx_live!=3U || mg_health(h,e)!=7U || SG_RESULTS[1].reserved!=2U) return;
        /* Never reset Core1-owned fields here. A nonzero mailbox is invalid
         * at a new boot; only the full-reset bootstrap may clear it. */
        if(D03->request || D03->phase) {
            rt_kprintf("[D03-REJECT] stale mailbox\n"); d03_requested=2U; return;
        }
        d03_requested=1U; vclp_dmb(); D03->request=D03_REQUEST; vclp_dsb();
        rt_kprintf("[D03-REQUEST] core=1 stack=%u\n",D03_STACK_BYTES);
    }
    if(d03_requested!=1U) return;
    uint32_t phase=D03->phase; vclp_dmb();
    if(phase==d03_last_phase && now-d03_last_log<120000000ULL) return;
    /* Only read immutable result fields after a terminal publication. */
    if(phase==D03_PASS || phase==D03_FAIL) {
        uint32_t rc=D03->result, before=D03->heap_before, after=D03->heap_after;
        uint32_t total=D03->heap_total, peak=D03->heap_peak, elapsed=D03->elapsed_ticks;
        vclp_dmb(); if(D03->phase!=phase) return;
        rt_kprintf("[D03-RESULT] phase=%u rc=%u ticks=%u stack=%u\n",phase,rc,elapsed,D03->stack_bytes);
        rt_kprintf("[D03-HEAP] total=%u before=%u after=%u peak=%u\n",total,before,after,peak);
    } else rt_kprintf("[D03-STATE] phase=%u\n",phase);
    d03_last_phase=phase; d03_last_log=now;
}
#endif
