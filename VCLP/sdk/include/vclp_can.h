#ifndef VCLP_CAN_H
#define VCLP_CAN_H

#include <stdint.h>
#include <string.h>

/* ICD-05 byte layout. These helpers add no ABI entry or native struct layout. */
enum { VCLP_CAN_TX_BYTES = 96, VCLP_CAN_IDE = 1, VCLP_CAN_FDF = 2,
       VCLP_CAN_BRS = 4, VCLP_CAN_RTR = 16 };

static inline void vclp_can_store_le(uint8_t* bytes, uint64_t value, unsigned width) {
    for (unsigned i = 0; i < width; ++i) {
        bytes[i] = (uint8_t)value;
        value >>= 8;
    }
}

static inline void vclp_can_tx_header(uint8_t bytes[VCLP_CAN_TX_BYTES],
                                      uint64_t earliest, uint64_t deadline, uint32_t request_id,
                                      uint32_t can_id, uint8_t bus, uint8_t dlc, uint8_t flags,
                                      uint8_t length, uint8_t priority) {
    memset(bytes, 0, VCLP_CAN_TX_BYTES);
    vclp_can_store_le(bytes, earliest, 8);
    vclp_can_store_le(bytes + 8, deadline, 8);
    vclp_can_store_le(bytes + 16, request_id, 4);
    vclp_can_store_le(bytes + 20, can_id, 4);
    bytes[24] = bus;
    bytes[25] = dlc;
    bytes[26] = flags;
    bytes[27] = length;
    bytes[28] = priority;
}
#endif
