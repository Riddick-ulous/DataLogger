#include "core/signal_store/store.hpp"

#include <atomic>
#include <chrono>
#include <cstdlib>
#include <iostream>
#include <limits>
#include <new>
#include <thread>

using namespace vclp::signal_store;

static std::atomic<std::size_t> allocation_count{0};

void* operator new(std::size_t size) {
    if (void* memory = std::malloc(size == 0 ? 1 : size)) {
        allocation_count.fetch_add(1, std::memory_order_relaxed);
        return memory;
    }
    throw std::bad_alloc();
}

void* operator new[](std::size_t size) { return ::operator new(size); }
void operator delete(void* memory) noexcept { std::free(memory); }
void operator delete[](void* memory) noexcept { std::free(memory); }
void operator delete(void* memory, std::size_t) noexcept { std::free(memory); }
void operator delete[](void* memory, std::size_t) noexcept { std::free(memory); }

static void check(bool condition) {
    if (!condition) std::abort();
}

int main() {
    try {
        Store too_many(kMaxSlots + 1);
        std::abort();
    } catch (const std::invalid_argument&) {
    }
    Store store(kMaxSlots);
    check(store.size() == 65536);
    std::cout << "reserved_slot_bytes=" << store.reserved_slot_bytes() << '\n';
    check(store.configure(65535, 7, 5));
    check(!store.configure(65535, 8, 5));
    Value initial{.bits = 42, .source_ns = 100, .rx_ns = 110,
                  .source_seq = 1, .epoch = 2, .generation = 3,
                  .quality = 1, .type = 5};
    check(!store.publish(65535, 8, initial));
    Value wrong_type = initial;
    wrong_type.type = 6;
    check(!store.publish(65535, 7, wrong_type));
    Value snapshot;
    check(!store.read(65535, snapshot));
    check(store.publish(65535, 7, initial));
    check(store.read(65535, snapshot));
    check(store.configure(1, 10, 5));
    Value wrap = initial;
    wrap.source_seq = std::numeric_limits<std::uint32_t>::max();
    check(store.publish(1, 10, wrap));
    wrap.source_seq = 0;
    check(store.publish(1, 10, wrap));
    check(store.read(1, snapshot) && snapshot.source_seq == 0);
    check(store.read(65535, snapshot));
    const auto allocations_before = allocation_count.load(std::memory_order_relaxed);
    for (std::uint32_t sequence = 1; sequence <= 1000; ++sequence) {
        Value measured = initial;
        measured.source_seq = sequence;
        check(store.publish(1, 10, measured));
        check(store.read(1, snapshot));
        check(snapshot.source_seq == sequence);
    }
    check(allocation_count.load(std::memory_order_relaxed) == allocations_before);
    const auto benchmark_start = std::chrono::steady_clock::now();
    for (std::uint32_t sequence = 1001; sequence <= 11000; ++sequence) {
        Value measured = initial;
        measured.source_seq = sequence;
        check(store.publish(1, 10, measured));
        check(store.read(1, snapshot) && snapshot.source_seq == sequence);
    }
    const auto benchmark_ns = std::chrono::duration_cast<std::chrono::nanoseconds>(
        std::chrono::steady_clock::now() - benchmark_start).count();
    check(allocation_count.load(std::memory_order_relaxed) == allocations_before);
    std::cout << "publish_read_pairs=10000 elapsed_ns=" << benchmark_ns
              << " allocation_delta=0\n";
    check(snapshot.bits == 42 && snapshot.source_ns == 100 && snapshot.quality == 1);
    Value duplicate = initial;
    duplicate.bits = 99;
    check(!store.publish(65535, 7, duplicate));
    check(store.read(65535, snapshot) && snapshot.bits == 42);
    Value older = duplicate;
    older.source_seq = 0;
    check(!store.publish(65535, 7, older));
    check(store.read(65535, snapshot) && snapshot.bits == 42);
    Value reset = duplicate;
    reset.source_seq = 0;
    reset.quality = kQualitySourceReset;
    check(store.publish(65535, 7, reset));
    check(store.read(65535, snapshot));
    check(snapshot.bits == 99 && snapshot.source_seq == 0 &&
          (snapshot.quality & kQualitySourceReset));
    check(store.publish(65535, 7, initial));
    check(store.read(65535, snapshot));
    const auto fresh = evaluate_timing(snapshot, 150, 50, {true, true, true});
    check(fresh.age_ns == 50 && fresh.latency_ns == 10);
    check(fresh.effective_quality == 1 && fresh.original.quality == 1);
    const auto stale = evaluate_timing(snapshot, 151, 50, {true, true, true});
    check(stale.age_ns == 51 && (stale.effective_quality & kQualityStale));
    check(stale.original.quality == 1);
    const auto unknown = evaluate_timing(snapshot, 151, 50, {false, true, true});
    check(!unknown.age_ns && !unknown.latency_ns);
    check(unknown.effective_quality & kQualityTimeUncertain);
    const auto unsynced = evaluate_timing(snapshot, 151, 50, {true, true, false});
    check(!unsynced.age_ns && (unsynced.effective_quality & kQualityTimeUncertain));
    const auto future = evaluate_timing(snapshot, 99, 50, {true, true, true});
    check(!future.age_ns && (future.effective_quality & kQualityTimeUncertain));
    Value reversed_rx = snapshot;
    reversed_rx.rx_ns = 99;
    const auto invalid_latency = evaluate_timing(reversed_rx, 150, 50, {true, true, true});
    check(!invalid_latency.latency_ns &&
          (invalid_latency.effective_quality & kQualityTimeUncertain));
    Value invalid_original = snapshot;
    invalid_original.quality = 0;
    const auto unselected = evaluate_replacement(invalid_original, std::nullopt, 100);
    check(!unselected.substituted && unselected.effective.quality == 0);
    Replacement replacement{.value = initial, .source_id = 71, .valid_until_ns = 200};
    replacement.value.bits = 1234;
    replacement.value.source_ns = 120;
    const auto selected = evaluate_replacement(invalid_original, replacement, 200);
    check(selected.substituted && selected.original.bits == invalid_original.bits &&
          selected.original.quality == 0 && selected.effective.bits == 1234 &&
          selected.effective.source_ns == 120 &&
          selected.effective.quality == (kQualityValid | kQualitySubstituted) &&
          selected.replacement_source_id == 71);
    check(!evaluate_replacement(invalid_original, replacement, 201).substituted);
    replacement.value.type = 6;
    check(!evaluate_replacement(invalid_original, replacement, 199).substituted);
    replacement.value.type = 5;
    replacement.value.quality = 0;
    check(!evaluate_replacement(invalid_original, replacement, 199).substituted);
    replacement.value.quality = kQualityValid;
    replacement.source_id = 0;
    check(!evaluate_replacement(invalid_original, replacement, 199).substituted);
    check(store.configure(0, 9, 5));
    std::atomic<bool> done{false};
    std::thread writer([&] {
        for (std::uint64_t n = 1; n <= 100000; ++n) {
            const auto sequence = static_cast<std::uint32_t>(n <= 50000 ? n : n - 50001);
            const auto quality = static_cast<std::uint8_t>(
                n == 50001 ? kQualitySourceReset : (n & 1U ? 1U : 4U));
            Value value{.bits = n, .source_ns = n, .rx_ns = n,
                        .source_seq = sequence,
                        .epoch = 2, .generation = 3, .quality = quality, .type = 5};
            check(store.publish(0, 9, value));
        }
        done.store(true, std::memory_order_release);
    });
    while (!done.load(std::memory_order_acquire)) {
        if (store.read(0, snapshot)) {
            check(snapshot.bits == snapshot.source_ns);
            check(snapshot.bits == snapshot.rx_ns);
            check(snapshot.source_seq == (snapshot.bits <= 50000 ? snapshot.bits : snapshot.bits - 50001));
            check(snapshot.quality == (snapshot.bits == 50001 ? kQualitySourceReset :
                  (snapshot.bits & 1U ? 1U : 4U)));
        }
    }
    writer.join();
    check(store.read(0, snapshot) && snapshot.bits == 100000 &&
          snapshot.source_seq == 49999 && snapshot.quality == 4);
    return 0;
}
