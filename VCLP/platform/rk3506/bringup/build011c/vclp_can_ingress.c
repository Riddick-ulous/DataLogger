/* SN00 passive CAN acquisition candidate. This is a diagnostic tap, not the
 * production capture queue or a synchronized timestamp domain. Core0 only.
 * No TX requests, no ACK in silent mode, no heap/printf in the ISR. */
#define PRX_N 128U
#define PRX_DRAIN 8U
struct prx_record { uint64_t ticks; uint32_t seq,id; uint8_t bus,dlc,len,flags; uint8_t data[64]; };
static struct prx_record prx_ring[PRX_N];
static uint32_t prx_seq,prx_count[2],prx_invalid,prx_errors[2],prx_sticky[2],prx_attempted,prx_stopped,prx_safe;
static volatile uint32_t prx_live;
static const uint8_t prx_lengths[16]={0,1,2,3,4,5,6,7,8,12,16,20,24,32,48,64};
static unsigned prx_decode(struct prx_record *p,uint32_t info,uint32_t id,const uint32_t words[16],unsigned bus,uint64_t ticks){
    unsigned dlc=(info&CAN_FD_RXFRAMEINFO_RXDATA_LENGTH_MASK)>>CAN_FD_RXFRAMEINFO_RXDATA_LENGTH_SHIFT;
    unsigned flags=0;
    if(info&CAN_FD_RXFRAMEINFO_RXFRAME_FORMAT_MASK)flags|=1U;
    if(info&CAN_FD_RXFRAMEINFO_RX_FDF_MASK)flags|=2U;
    if(info&CAN_FD_RXFRAMEINFO_RX_BRS_MASK)flags|=4U;
    if(info&CAN_FD_RXFRAMEINFO_RX_RTR_MASK)flags|=16U;
    if((!(flags&2U)&&(dlc>8U||(flags&4U)))||((flags&2U)&&(flags&16U))||id>((flags&1U)?0x1fffffffU:0x7ffU))return 0;
    unsigned len=(flags&16U)?0U:prx_lengths[dlc];
    p->ticks=ticks;p->id=id;p->bus=(uint8_t)bus;p->dlc=(uint8_t)dlc;p->len=(uint8_t)len;p->flags=(uint8_t)flags;
    for(unsigned i=0;i<64U;++i)p->data[i]=i<len?(uint8_t)(words[i/4U]>>(8U*(i%4U))):0;
    return 1;
}
static void prx_drain(unsigned b,unsigned budget){
    struct CAN_REG *r=ct[b].r;
    for(unsigned i=0;i<budget;++i){
        uint32_t st=r->STR_STATE;if(ct_words(st)<18U||!ct_frames(st))break;
        uint64_t ticks=ipc_counter();uint32_t info=r->RX_FIFO_RDATA,id=r->RX_FIFO_RDATA,words[16];
        for(unsigned j=0;j<16U;++j)words[j]=r->RX_FIFO_RDATA;
        struct prx_record p;
        if(!prx_decode(&p,info,id,words,2U*(mg_role-1U)+b,ticks)){++prx_invalid;continue;}
        if(prx_seq==UINT32_MAX){++prx_invalid;continue;} /* no cursor wrap ambiguity */
        p.seq=++prx_seq;prx_ring[(p.seq-1U)%PRX_N]=p;++prx_count[b];
    }
}
static void prx_irq(int vector,void *arg){
    struct ct_state *s=arg;unsigned b=s==&ct[1];struct CAN_REG *r=s->r;uint32_t raw=r->INT;
    r->INT=raw;vclp_dsb();
    if((uint32_t)vector!=s->irq||!(prx_live&(1U<<b))||!(raw&(CAN_INT_RX_FINISH_INT_MASK|CT_BAD_IRQ))){
        r->INT_MASK=CT_ALL_IRQ;r->MODE=0;prx_live&=~(1U<<b);++prx_errors[b];prx_sticky[b]|=raw;vclp_dsb();return;
    }
    if(raw&CT_BAD_IRQ){++prx_errors[b];prx_sticky[b]|=raw&CT_BAD_IRQ;}
    if(raw&CAN_INT_BUS_OFF_INT_MASK){r->INT_MASK=CT_ALL_IRQ;r->MODE=0;prx_live&=~(1U<<b);vclp_dsb();return;}
    prx_drain(b,PRX_DRAIN);
}
static unsigned prx_stop(void){
    if(prx_stopped)return prx_safe;
    prx_stopped=1;unsigned ok=1;
    rt_base_t irq=rt_hw_interrupt_disable();prx_live=0;
    for(unsigned b=0;b<2U;++b)if(ct[b].accessible){
        struct CAN_REG *r=ct[b].r;r->INT_MASK=CT_ALL_IRQ;r->MODE=0;HAL_GIC_Disable(ct[b].irq);r->INT=r->INT;HAL_GIC_ClearPending(ct[b].irq);vclp_dsb();
        if(r->MODE||HAL_GIC_GetEnableState(ct[b].irq))ok=0;
    }
    rt_hw_interrupt_enable(irq);
    if(!cm_restore())ok=0;
    if(ok)for(unsigned b=0;b<2U;++b)ct[b].accessible=0;
    prx_safe=ok;return ok;
}
static unsigned prx_start(void){
    prx_attempted=1;
    if(!cm_begin()||!ct_setup_mode(0,1)||!ct_setup_mode(1,1)||!ct_pinmux())goto fail;
    for(unsigned b=0;b<2U;++b){
        struct ct_state *s=&ct[b];struct CAN_REG *r=s->r;
        rt_hw_interrupt_install(s->irq,prx_irq,s,"canrx");
        if(!vclp_diag_can_irq_prepare(s->irq))goto fail;
        r->INT=r->INT;HAL_GIC_ClearPending(s->irq);
        r->MODE=CAN_MODE_SILENT_MODE_MASK;r->MODE=CAN_MODE_SILENT_MODE_MASK|CAN_MODE_WORK_MODE_MASK;vclp_dsb();
        if(r->MODE!=(CAN_MODE_SILENT_MODE_MASK|CAN_MODE_WORK_MODE_MASK))goto fail;
        if(HAL_GIC_Enable(s->irq)!=HAL_OK||!HAL_GIC_GetEnableState(s->irq))goto fail;
        prx_live|=1U<<b;r->INT_MASK=CT_ALL_IRQ&~(CAN_INT_RX_FINISH_INT_MASK|CT_BAD_IRQ);vclp_dsb();
    }
    rt_kprintf("[VCLP-CAN-RX] ready=%u mode=silent bitrate=1000000/4000000\n",prx_live);return 1;
fail:
    rt_kprintf("[VCLP-CAN-RX] init failed; stop=%u\n",prx_stop());return 0;
}
/* Poll backup only drains one complete record per controller, with IRQ
 * exclusion. Interrupt handling remains primary. No lossless/WCET claim. */
static void prx_service(void){
    rt_base_t irq=rt_hw_interrupt_disable();
    for(unsigned b=0;b<2U;++b)if(prx_live&(1U<<b))prx_drain(b,1);
    rt_hw_interrupt_enable(irq);
}
static void prx_le32(uint8_t *p,uint32_t v){p[0]=(uint8_t)v;p[1]=(uint8_t)(v>>8);p[2]=(uint8_t)(v>>16);p[3]=(uint8_t)(v>>24);}
/* op5 cursor = last observed sequence. Reply BE diagnostic header, then
 * ICD-05 CAN_RAW LE record with delta=0 relative to supplied local ticks.
 * Hardware ESI unavailable from audited FIFO info; host marks it unknown. */
static unsigned prx_read(uint32_t after,uint8_t *out,unsigned *rc){
    struct prx_record p;unsigned present=0;uint32_t latest,oldest;
    rt_base_t irq=rt_hw_interrupt_disable();latest=prx_seq;oldest=latest>PRX_N?latest-PRX_N+1U:1U;
    *rc=0;
    if(after>latest)*rc=3;
    else if(after==latest)*rc=1;
    else {uint32_t want=after+1U;if(want<oldest){want=oldest;*rc=2;}p=prx_ring[(want-1U)%PRX_N];present=p.seq==want;if(!present)*rc=3;}
    mg_w32(out,oldest);mg_w32(out+4,latest);mg_w32(out+8,prx_count[0]);mg_w32(out+12,prx_count[1]);
    mg_w32(out+16,prx_invalid);mg_w32(out+20,prx_errors[0]);mg_w32(out+24,prx_errors[1]);mg_w32(out+28,prx_live);
    mg_w32(out+32,prx_sticky[0]);mg_w32(out+36,prx_sticky[1]);
    rt_hw_interrupt_enable(irq);
    mg_w64(out+40,present?p.ticks:0);if(!present)return 48U;
    uint8_t *r=out+48;unsigned n=24U+((p.len+3U)&~3U);mg_zero(r,n);
    prx_le32(r,p.seq);prx_le32(r+8,p.id);r[12]=p.bus;r[13]=p.dlc;r[14]=p.len;r[15]=p.flags;r[16]=1;
    mg_copy(r+24,p.data,p.len);return 48U+n;
}
