#pragma once
#include <algorithm>
#include <cstdint>
#include <deque>
#include <functional>
#include <semaphore>
#include <vector>

// Hoare signal-and-wait monitor. Only its owner touches bookkeeping.
class Monitor {
public:
  std::binary_semaphore mutex{1};
  std::binary_semaphore next{0};
  int next_count = 0;
  void enter() { mutex.acquire(); }
  void leave() {
    if (next_count)
      next.release();
    else
      mutex.release();
  }
  struct Waiter {
    std::binary_semaphore gate{0};
    int worker;
    uint64_t request;
  };
  struct Condition {
    std::binary_semaphore x_sem{0};
    int x_count = 0;
    std::deque<Waiter *> fifo;
    uint64_t waits = 0, returns = 0, signals = 0, broadcasts = 0;
    uint64_t empty_signals = 0, useful = 0, unnecessary = 0;
    int peak_waiters = 0;
    std::function<void(const char *, int, uint64_t)> trace;
    void wait(Monitor &m, int worker, uint64_t request) {
      Waiter w;
      w.worker = worker;
      w.request = request;
      ++x_count;
      ++waits;
      fifo.push_back(&w);
      peak_waiters = std::max(peak_waiters, x_count);
      if (trace) trace("enqueue", worker, request);
      m.leave();
      // Gate selects the intended recipient of the textbook x_sem.
      w.gate.acquire();
      x_sem.acquire();
      --x_count;
      ++returns;
      if (trace) trace("return", worker, request);
    }
    void signal(Monitor &m) {
      if (fifo.empty()) {
        ++empty_signals;
        return; // Notifications are never stored.
      }
      auto *w = fifo.front();
      fifo.pop_front();
      ++signals;
      ++m.next_count;
      if (trace) trace("handoff", w->worker, w->request);
      w->gate.release();
      x_sem.release();
      m.next.acquire();
      --m.next_count;
    }
    void broadcast(Monitor &m) {
      ++broadcasts;
      const auto snapshot = fifo.size();
      // Re-waiters append at the tail; each original waiter wakes once.
      for (size_t i = 0; i < snapshot; ++i)
        signal(m);
    }
  };
};
