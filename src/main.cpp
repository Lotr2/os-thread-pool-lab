#include "monitor.hpp"
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <memory>
#include <random>
#include <sstream>
#include <stdexcept>
#include <thread>
#include <unordered_set>
#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <psapi.h>
#else
#include <sys/resource.h>
#endif
using Clock = std::chrono::steady_clock;
using namespace std::chrono_literals;
double ms(Clock::duration d) {
  return std::chrono::duration<double, std::milli>(d).count();
}
struct Config {
  std::string mode = "cv", granularity = "operation", pattern = "steady",
              target = "uniform", trace, out = "runtime/run", staged;
  int files = 3, workers = 8, requests = 120, rate = 80, read = 50, poll = 10,
      service = 0, bytes = 4096, seed = 42;
  bool live = false, tracing = false, minimal = false;
  int duration = 0;
};
struct Task {
  uint64_t id;
  int file;
  bool write;
  double scheduled;
  double arrival = 0, dequeued = 0, admitted = 0, finished = 0;
  int worker = -1;
  bool ok = false;
  double io_end = 0;
};
struct FileState {
  int readers = 0, writers = 0, waiting_writers = 0, max_readers = 0;
  uint64_t version = 0, writes = 0;
};
struct Worker {
  std::string state = "starting";
  uint64_t task = 0;
  int file = -1;
  std::shared_ptr<std::atomic<bool>> at_mutex =
      std::make_shared<std::atomic<bool>>(false);
};
struct Header {
  uint64_t magic, version, id, checksum;
};
constexpr uint64_t MAGIC = 0x504F4F4C4C414231ULL;
uint64_t checksum(const std::vector<char> &b) {
  uint64_t h = 1469598103934665603ULL;
  for (size_t i = 0; i < b.size(); ++i)
    if (i < 24 || i >= 32) {
      h ^= static_cast<unsigned char>(b[i]);
      h *= 1099511628211ULL;
    }
  return h;
}
std::vector<char> record(int bytes, uint64_t version, uint64_t id) {
  std::vector<char> b(bytes);
  Header h{MAGIC, version, id, 0};
  std::memcpy(b.data(), &h, sizeof h);
  for (int i = 32; i < bytes; ++i)
    b[i] = char((version * 31 + id * 17 + i) % 251);
  h.checksum = checksum(b);
  std::memcpy(b.data(), &h, sizeof h);
  return b;
}
bool verify(const std::vector<char> &b, uint64_t version) {
  Header h{};
  if (b.size() < sizeof h)
    return false;
  std::memcpy(&h, b.data(), sizeof h);
  return h.magic == MAGIC && h.version == version && h.checksum == checksum(b);
}
struct Resources {
  double cpu;
  uint64_t peak;
  long long switches;
};
Resources resources() {
#ifdef _WIN32
  FILETIME create, exit, kernel, user;
  GetProcessTimes(GetCurrentProcess(), &create, &exit, &kernel, &user);
  ULARGE_INTEGER k{}, u{};
  k.LowPart = kernel.dwLowDateTime;
  k.HighPart = kernel.dwHighDateTime;
  u.LowPart = user.dwLowDateTime;
  u.HighPart = user.dwHighDateTime;
  PROCESS_MEMORY_COUNTERS p{};
  p.cb = sizeof p;
  GetProcessMemoryInfo(GetCurrentProcess(), &p, sizeof p);
  return {(k.QuadPart + u.QuadPart) / 1e7, uint64_t(p.PeakWorkingSetSize), -1};
#else
  rusage r{};
  getrusage(RUSAGE_SELF, &r);
  return {r.ru_utime.tv_sec + r.ru_utime.tv_usec / 1e6 + r.ru_stime.tv_sec +
              r.ru_stime.tv_usec / 1e6,
          uint64_t(r.ru_maxrss) * 1024, r.ru_nvcsw + r.ru_nivcsw};
#endif
}
class Experiment {
public:
  Config c;
  Monitor m;
  Monitor::Condition task_available;
  std::vector<std::unique_ptr<Monitor::Condition>> conditions;
  std::vector<FileState> files;
  std::vector<Worker> workers;
  std::vector<std::thread> pool;
  struct Native {
    std::thread thread;
    std::shared_ptr<std::atomic<bool>> done;
  };
  std::vector<Native> native;
  std::deque<Task> queue;
  std::vector<Task> results;
  std::deque<std::string> events;
  struct TraceEvent { double at; std::string kind, condition; int worker; uint64_t request; };
  std::vector<TraceEvent> trace_events;
  std::unique_ptr<std::binary_semaphore> stage_gates[3];
  std::counting_semaphore<64> stage_continue{0};
  std::atomic<bool> producer_stop{false}, observing{true};
  bool closing = false;
  uint64_t accepted = 0, checks = 0, failed = 0, useful = 0, unnecessary = 0,
           created = 0, live_threads = 0, peak_threads = 0, rejected = 0,
           errors = 0;
  int active_total = 0, max_active = 0, gates_peak = 0;
  std::unordered_set<uint64_t> ids;
  Clock::time_point start;
  double end_ms = 0, cpu_start = 0, pool_startup_ms = 0;
  Resources end_resources{};
  uint64_t poll_iterations = 0;
  double poll_elapsed_ms = 0;
  explicit Experiment(Config cfg) : c(std::move(cfg)), files(c.files) {
    int count = c.granularity == "global" ? 1
                : c.granularity == "file" ? c.files
                                          : c.files * 2;
    for (int i = 0; i < count; ++i)
      conditions.push_back(std::make_unique<Monitor::Condition>());
    std::filesystem::create_directories(c.out + "/files");
    for (int i = 0; i < c.files; ++i) {
      auto b = record(c.bytes, 0, 0);
      std::ofstream f(path(i), std::ios::binary | std::ios::trunc);
      f.write(b.data(), b.size());
      if (!f)
        throw std::runtime_error("Cannot initialize experiment files");
    }
    start = Clock::now();
    cpu_start = resources().cpu;
    if (c.tracing) {
      task_available.trace = [this](const char* kind,int w,uint64_t id){trace_events.push_back({now(),kind,"task_available",w,id});};
      for (size_t i=0;i<conditions.size();++i) {
        std::string name=c.granularity=="global"?"global":c.granularity=="file"?"file_"+std::to_string(i):(i%2?"write_":"read_")+std::to_string(i/2);
        conditions[i]->trace=[this,name](const char* kind,int w,uint64_t id){trace_events.push_back({now(),kind,name,w,id});};
      }
    }
  }
  std::string path(int i) const {
    return c.out + "/files/file_" + std::to_string(i) + ".bin";
  }
  double now() const { return ms(Clock::now() - start); }
  void event(const std::string &s) {
    if (!c.live)
      return;
    events.push_back(s);
    if (events.size() > 64)
      events.pop_front();
  }
  Monitor::Condition &condition(int i, bool write) {
    return *conditions[c.granularity == "global" ? 0
                       : c.granularity == "file" ? i
                                                 : 2 * i + (write ? 1 : 0)];
  }
  bool eligible(const Task &t) {
    auto &f = files[t.file];
    return !f.writers && (t.write ? f.readers == 0 : f.waiting_writers == 0);
  }
  void count_gates() {
    int n = task_available.x_count;
    for (auto &x : conditions)
      n += x->x_count;
    gates_peak = std::max(gates_peak, n);
  }
  void wake_file(int i) {
    if (c.mode != "cv" && c.mode != "thread")
      return;
    if (c.granularity != "operation") {
      condition(i, false).broadcast(m);
      return;
    }
    auto &f = files[i];
    if (!f.readers && !f.writers && f.waiting_writers)
      condition(i, true).signal(m);
    else if (!f.writers && !f.waiting_writers)
      condition(i, false).broadcast(m);
  }
  // Every call below begins with monitor ownership and returns owning it.
  void wait_for(Monitor::Condition &x, int w, uint64_t id,
                const std::string &state) {
    workers[w].state = state;
    count_gates();
    int pending = 1 + task_available.x_count;
    for (auto &item : conditions)
      pending += item->x_count;
    gates_peak = std::max(gates_peak, pending);
    x.wait(m, w, id);
    count_gates();
  }
  void retry(int w) {
    auto phase = workers[w].at_mutex;
    workers[w].state = c.mode == "poll" ? "poll sleep" : "busy check";
    m.leave();
    auto before=Clock::now();
    if (c.mode == "poll")
      std::this_thread::sleep_for(std::chrono::milliseconds(c.poll));
    // No deliberate sleep or yield in busy mode. mutex.acquire may block.
    phase->store(true);
    m.enter();
    phase->store(false);
    if(c.mode=="poll"){++poll_iterations;poll_elapsed_ms+=ms(Clock::now()-before);}
  }
  bool io(const Task &t, uint64_t version) {
    if(!c.staged.empty()){
      if(t.id<=3)stage_gates[t.id-1]->acquire();
      else stage_continue.acquire();
    }
    if (c.service)
      std::this_thread::sleep_for(std::chrono::milliseconds(c.service));
    if (t.write) {
      auto b = record(c.bytes, version, t.id);
      std::fstream f(path(t.file),
                     std::ios::binary | std::ios::in | std::ios::out);
      f.seekp(0);
      f.write(b.data(), b.size());
      f.flush();
      return bool(f);
    }
    std::vector<char> b(c.bytes);
    std::ifstream f(path(t.file), std::ios::binary);
    f.read(b.data(), b.size());
    return bool(f) && verify(b, version);
  }
  void execute(Task t, int w) {
    // Owner entered by run_worker or submit's native thread.
    auto &f = files[t.file];
    workers[w].task = t.id;
    workers[w].file = t.file;
    if (t.write)
      ++f.waiting_writers;
    bool woke = false;
    for (;;) {
      if(!c.minimal) ++checks;
      if (eligible(t)) {
        if (woke) {
          ++useful;
          ++condition(t.file,t.write).useful;
        }
        break;
      }
      if (woke) {
        ++unnecessary;
        ++condition(t.file,t.write).unnecessary;
      }
      if(!c.minimal) ++failed;
      if (c.mode == "cv" || c.mode == "thread") {
        wait_for(condition(t.file, t.write), w, t.id, "file condition");
        woke = true;
      } else
        retry(w);
    }
    if (t.write) {
      --f.waiting_writers;
      ++f.writers;
    } else {
      ++f.readers;
      f.max_readers = std::max(f.max_readers, f.readers);
    }
    if (f.writers > 1 || (f.writers && f.readers))
      ++errors;
    ++active_total;
    max_active = std::max(max_active, active_total);
    uint64_t version = f.version + (t.write ? 1 : 0);
    workers[w].state = t.write ? "writing" : "reading";
    t.admitted = now();
    if(c.tracing)trace_events.push_back({now(),"reserve","file_"+std::to_string(t.file),w,t.id});
    auto phase = workers[w].at_mutex;
    event("W" + std::to_string(w) + " admitted #" + std::to_string(t.id) +
          (t.write ? " WRITE " : " READ ") + "F" + std::to_string(t.file));
    m.leave();
    try {
      t.ok = io(t, version);
    } catch (...) {
      t.ok = false;
    }
    t.io_end=now();
    // Worker state remains I/O until it obtains the bookkeeping monitor.
    phase->store(true);
    m.enter();
    phase->store(false);
    t.finished = now();
    if (!t.ok)
      ++errors;
    if (t.write) {
      --f.writers;
      if (t.ok) {
        f.version = version;
        ++f.writes;
      }
    } else
      --f.readers;
    --active_total;
    if(c.tracing)trace_events.push_back({now(),"release","file_"+std::to_string(t.file),w,t.id});
    results.push_back(t);
    workers[w].task = 0;
    workers[w].file = -1;
    event("W" + std::to_string(w) + " released F" + std::to_string(t.file) +
          " #" + std::to_string(t.id));
    wake_file(t.file);
  }
  void run_worker(int w) {
    m.enter();
    ++live_threads;
    peak_threads = std::max(peak_threads, live_threads);
    for (;;) {
      bool woke = false;
      while (queue.empty() && !closing) {
        if(!c.minimal){++checks;++failed;}
        if (woke) {
          ++unnecessary;
          ++task_available.unnecessary;
        }
        if (c.mode == "cv") {
          wait_for(task_available, w, 0, "task condition");
          woke = true;
        } else
          retry(w);
      }
      if (queue.empty() && closing)
        break;
      if (woke) {
        ++useful;
        ++task_available.useful;
      }
      auto t = queue.front();
      queue.pop_front();
      t.dequeued = now();
      t.worker = w;
      execute(t, w);
    }
    --live_threads;
    workers[w].state = "finished";
    m.leave();
  }
  void launch() {
    if (c.mode == "thread")
      return;
    m.enter();
    workers.resize(c.workers);
    m.leave();
    for (int i = 0; i < c.workers; ++i) {
      pool.emplace_back([this, i] { run_worker(i); });
      m.enter();
      ++created;
      m.leave();
    }
    pool_startup_ms=now();
  }
  void reap() {
    for (auto it = native.begin(); it != native.end();) {
      if (it->done->load()) {
        it->thread.join();
        it = native.erase(it);
      } else
        ++it;
    }
  }
  bool submit(Task t) {
    if (c.mode == "thread")
      reap();
    m.enter();
    if (closing || t.file < 0 || t.file >= c.files ||
        !ids.insert(t.id).second) {
      ++rejected;
      m.leave();
      return false;
    }
    // Native thread cap is explicit; any rejection invalidates comparison.
    if (c.mode == "thread" && native.size() >= 512) {
      ++rejected;
      m.leave();
      return false;
    }
    t.arrival = now();
    ++accepted;
    if (c.mode == "thread") {
      int w = int(workers.size());
      workers.emplace_back();
      ++created;
      auto done = std::make_shared<std::atomic<bool>>(false);
      m.leave();
      try {
        native.push_back({std::thread([this, t, w, done]() mutable {
                            m.enter();
                            ++live_threads;
                            peak_threads = std::max(peak_threads, live_threads);
                            t.worker = w;
                            t.dequeued = now();
                            execute(t, w);
                            --live_threads;
                            workers[w].state = "finished";
                            m.leave();
                            done->store(true);
                          }),
                          done});
      } catch (...) {
        m.enter();
        --accepted;
        ++rejected;
        ++errors;
        m.leave();
      }
    } else {
      queue.push_back(t);
      event("Queued #" + std::to_string(t.id));
      if (c.mode == "cv")
        task_available.signal(m);
      m.leave();
    }
    return true;
  }
  void finish() {
    m.enter();
    closing = true;
    if (c.mode == "cv")
      task_available.broadcast(m);
    m.leave();
    for (auto &t : pool)
      t.join();
    for (auto &n : native)
      n.thread.join();
    m.enter();
    end_ms = now();
    // Freeze process measurements before correctness validation and CSV export.
    end_resources = resources();
    for (int i = 0; i < c.files; ++i) {
      std::vector<char> b(c.bytes);
      std::ifstream f(path(i), std::ios::binary);
      f.read(b.data(), b.size());
      if (!f || !verify(b, files[i].version) ||
          files[i].version != files[i].writes)
        ++errors;
    }
    std::unordered_set<uint64_t> seen;
    for (auto &t : results)
      if (!seen.insert(t.id).second)
        ++errors;
    if (results.size() != accepted)
      ++errors;
    m.leave();
  }
  double percentile(double q) const {
    std::vector<double> v;
    for (auto &t : results)
      v.push_back(t.finished - t.arrival);
    if (v.empty())
      return 0;
    std::sort(v.begin(), v.end());
    return v[size_t(q * (v.size() - 1))];
  }
  std::string summary(bool final = false) {
    auto r = final ? end_resources : resources();
    double elapsed = final ? end_ms : now();
    double cpu = r.cpu - cpu_start;
    uint64_t waits = task_available.waits, returns = task_available.returns,
             signals = task_available.signals,
             broadcasts = task_available.broadcasts;
    for (auto &x : conditions) {
      waits += x->waits;
      returns += x->returns;
      signals += x->signals;
      broadcasts += x->broadcasts;
    }
    int logical = int(conditions.size()) + 1;
    std::ostringstream s;
    s << "{\"mode\":\"" << c.mode << "\",\"granularity\":\"" << c.granularity
      << "\",\"synthetic_service_ms\":" << c.service
      << ",\"elapsed_ms\":" << elapsed << ",\"accepted\":" << accepted
      << ",\"completed\":" << results.size() << ",\"rejected\":" << rejected
      << ",\"errors\":" << errors << ",\"throughput_rps\":"
      << (elapsed > 0 ? results.size() * 1000 / elapsed : 0)
      << ",\"latency_p50_ms\":" << percentile(.5)
      << ",\"latency_p95_ms\":" << percentile(.95) << ",\"cpu_seconds\":" << cpu
      << ",\"cpu_core_equivalents\":"
      << (elapsed > 0 ? cpu * 1000 / elapsed : 0)
      << ",\"logical_cores\":" << std::thread::hardware_concurrency()
      << ",\"peak_rss_bytes\":" << r.peak << ",\"os_context_switches\":"
      << (r.switches < 0 ? "null" : std::to_string(r.switches))
      << ",\"created_threads\":" << created
      << ",\"peak_live_threads\":" << peak_threads << ",\"checks\":" << checks
      << ",\"failed_checks\":" << failed << ",\"condition_waits\":" << waits
      << ",\"wait_returns\":" << returns << ",\"useful_wakes\":" << useful
      << ",\"unnecessary_wakes\":" << unnecessary << ",\"signals\":" << signals
      << ",\"broadcasts\":" << broadcasts
      << ",\"max_active_operations\":" << max_active
      << ",\"logical_conditions\":"
      << ((c.mode == "cv" || c.mode == "thread") ? logical : 0)
      << ",\"base_semaphores\":"
      << ((c.mode == "cv" || c.mode == "thread") ? logical + 2 : 2)
      << ",\"allocated_base_semaphores\":" << logical + 2
      << ",\"peak_waiter_gate_semaphores\":" << gates_peak
      << ",\"condition_object_bytes\":" << sizeof(Monitor::Condition)
      << ",\"waiter_bytes\":" << sizeof(Monitor::Waiter)
      << ",\"pool_startup_ms\":" << pool_startup_ms
      << ",\"poll_iterations\":" << poll_iterations
      << ",\"mean_poll_elapsed_ms\":" << (poll_iterations?poll_elapsed_ms/poll_iterations:0)
      << ",\"minimal_counters\":" << (c.minimal?"true":"false") << "}";
    return s.str();
  }
  std::string snapshot() {
    m.enter();
    count_gates();
    std::ostringstream s;
    s << "{\"metrics\":" << summary()
      << ",\"closing\":" << (closing ? "true" : "false")
      << ",\"queue_total\":" << queue.size() << ",\"queue\":[";
    bool sep = false;
    int shown = 0;
    for (auto &t : queue) {
      if (shown++ == 128)
        break;
      if (sep)
        s << ',';
      sep = true;
      s << "{\"id\":" << t.id << ",\"file\":" << t.file
        << ",\"write\":" << (t.write ? "true" : "false") << "}";
    }
    s << "],\"files\":[";
    for (int i = 0; i < c.files; ++i) {
      if (i)
        s << ',';
      auto &f = files[i];
      s << "{\"id\":" << i << ",\"readers\":" << f.readers
        << ",\"writer\":" << f.writers
        << ",\"waiting_writers\":" << f.waiting_writers
        << ",\"version\":" << f.version << ",\"max_readers\":" << f.max_readers
        << "}";
    }
    s << "],\"workers\":[";
    size_t first = workers.size() > 128 ? workers.size() - 128 : 0;
    for (size_t i = first; i < workers.size(); ++i) {
      if (i > first)
        s << ',';
      auto &w = workers[i];
      s << "{\"id\":" << i << ",\"state\":\""
        << (w.at_mutex->load() ? "state semaphore" : w.state)
        << "\",\"task\":" << w.task << ",\"file\":" << w.file << "}";
    }
    s << "],\"conditions\":[";
    auto emit = [&](Monitor::Condition &x, const std::string &name) {
      s << "{\"name\":\"" << name << "\",\"count\":" << x.x_count
        << ",\"ids\":[";
      bool first = true;
      for (auto *w : x.fifo) {
        if (!first)
          s << ',';
        first = false;
        s << "{\"worker\":" << w->worker << ",\"request\":" << w->request
          << "}";
      }
      s << "]}";
    };
    emit(task_available, "task_available");
    for (size_t i = 0; i < conditions.size(); ++i) {
      s << ',';
      emit(*conditions[i],
           c.granularity == "global" ? "file_access"
           : c.granularity == "file"
               ? "file_" + std::to_string(i)
               : (i % 2 ? "can_write_" : "can_read_") + std::to_string(i / 2));
    }
    s << "],\"monitor\":{\"next_count\":" << m.next_count
      << ",\"ownership\":\"telemetry observer\"},\"events\":[";
    sep = false;
    for (auto &e : events) {
      if (sep)
        s << ',';
      sep = true;
      s << '"' << e << '"';
    }
    s << "]}";
    m.leave();
    return s.str();
  }
  void save() {
    std::ofstream f(c.out + "/requests.csv");
    f << "id,file,write,scheduled_ms,arrival_ms,arrival_lateness_ms,queue_ms,"
         "admission_ms,operation_ms,latency_ms,worker,ok,dequeued_ms,admitted_ms,io_end_ms,finished_ms\n";
    for (auto &t : results)
      f << t.id << ',' << t.file << ',' << t.write << ',' << t.scheduled << ','
        << t.arrival << ',' << t.arrival - t.scheduled << ','
        << t.dequeued - t.arrival << ',' << t.admitted - t.dequeued << ','
        << t.finished - t.admitted << ',' << t.finished - t.arrival << ','
        << t.worker << ',' << t.ok << ',' << t.dequeued << ',' << t.admitted << ',' << t.io_end << ',' << t.finished << '\n';
    std::ofstream ev(c.out+"/events.csv");ev<<"at_ms,kind,condition,worker,request\n";
    for(auto& e:trace_events)ev<<e.at<<','<<e.kind<<','<<e.condition<<','<<e.worker<<','<<e.request<<'\n';
    std::ofstream cv(c.out+"/conditions.csv");cv<<"condition,waits,returns,signals,empty_signals,broadcasts,useful,unnecessary,peak_waiters\n";
    auto row=[&](Monitor::Condition& x,const std::string& name){cv<<name<<','<<x.waits<<','<<x.returns<<','<<x.signals<<','<<x.empty_signals<<','<<x.broadcasts<<','<<x.useful<<','<<x.unnecessary<<','<<x.peak_waiters<<'\n';};
    row(task_available,"task");for(size_t i=0;i<conditions.size();++i)row(*conditions[i],"file_condition_"+std::to_string(i));
    std::ofstream(c.out + "/summary.json") << summary(true) << '\n';
  }
};
std::vector<Task> trace(const Config &c) {
  std::vector<Task> v;
  if (!c.trace.empty()) {
    std::ifstream f(c.trace);
    if (!f)
      throw std::runtime_error("Trace not found");
    std::string line;
    std::getline(f, line);
    std::unordered_set<uint64_t> ids;
    double previous = -1;
    while (std::getline(f, line)) {
      std::replace(line.begin(), line.end(), ',', ' ');
      std::istringstream in(line);
      Task t{};
      int write;
      if (!(in >> t.id >> t.file >> write >> t.scheduled) ||
          !ids.insert(t.id).second || t.file < 0 || t.file >= c.files ||
          (write != 0 && write != 1) || !std::isfinite(t.scheduled) ||
          t.scheduled < previous || t.scheduled < 0)
        throw std::runtime_error("Invalid trace");
      t.write = write;
      previous = t.scheduled;
      v.push_back(t);
    }
    return v;
  }
  std::mt19937 rng(c.seed);
  for (int i = 0; i < c.requests; ++i) {
    double at = c.pattern == "burst" ? (i / 12) * 12 * 1000.0 / c.rate
                                     : i * 1000.0 / c.rate;
    v.push_back({uint64_t(i + 1), c.target == "hot" ? 0 : int(rng() % c.files),
                 int(rng() % 100) >= c.read, at});
  }
  return v;
}
void monitor_tests() {
  Monitor m;
  Monitor::Condition x;
  std::vector<int> order;
  std::binary_semaphore ready{0};
  std::thread w([&] {
    m.enter();
    order.push_back(1);
    ready.release();
    x.wait(m, 0, 1);
    order.push_back(3);
    m.leave();
  });
  ready.acquire();
  m.enter();
  order.push_back(2);
  x.signal(m);
  order.push_back(4);
  x.signal(m);
  m.leave();
  w.join();
  if (order != std::vector<int>{1, 2, 3, 4})
    throw std::runtime_error("Hoare handoff failed");
  // Snapshot broadcast: one wrong-predicate waiter re-waits, without stealing a
  // second wake.
  Monitor::Condition shared;
  int wakes = 0;
  bool finish = false;
  std::counting_semaphore<10> queued{0};
  std::vector<std::thread> ts;
  for (int i = 0; i < 4; ++i)
    ts.emplace_back([&, i] {
      m.enter();
      queued.release();
      shared.wait(m, i, i);
      ++wakes;
      while (!finish)
        shared.wait(m, i, i);
      m.leave();
    });
  for (int i = 0; i < 4; ++i)
    queued.acquire();
  m.enter();
  shared.broadcast(m);
  if (wakes != 4 || shared.x_count != 4)
    throw std::runtime_error("Snapshot broadcast failed");
  finish = true;
  shared.broadcast(m);
  m.leave();
  for (auto &t : ts)
    t.join();
  if (shared.x_count || m.next_count)
    throw std::runtime_error("Stranded monitor waiter");
  std::cout << "Monitor tests passed: handoff, no-waiter signal, FIFO "
               "snapshot, re-wait, shutdown\n";
}
void staged_demo(Config c) {
  c.tracing=true;c.mode="cv";c.files=3;c.workers=12;c.service=0;
  Experiment e(c);for(auto& gate:e.stage_gates)gate=std::make_unique<std::binary_semaphore>(0);
  e.launch();
  auto await=[&](auto predicate){for(int i=0;i<10000;++i){e.m.enter();bool done=predicate();e.m.leave();if(done)return;std::this_thread::sleep_for(1ms);}throw std::runtime_error("Staged demo predicate timeout");};
  for(int i=0;i<3;++i)e.submit({uint64_t(i+1),i,true,e.now()});
  await([&]{return e.files[0].writers&&e.files[1].writers&&e.files[2].writers;});
  std::vector<Task> tasks=c.staged=="readers"?std::vector<Task>{{4,0,false,0},{5,0,false,0},{6,1,false,0},{7,2,false,0}}:std::vector<Task>{{4,0,true,0},{5,0,false,0},{6,1,true,0},{7,2,true,0}};
  for(auto t:tasks){e.submit(t);await([&]{for(auto& x:e.conditions)for(auto* w:x->fifo)if(w->request==t.id)return true;return false;});}
  e.m.enter();e.trace_events.push_back({e.now(),"stage_A_before","staging",-1,0});e.m.leave();
  e.stage_gates[0]->release();
  await([&]{return c.staged=="readers"?e.files[0].readers==2:e.files[0].writers==1&&e.results.size()==1;});
  e.m.enter();e.trace_events.push_back({e.now(),"stage_A_after","staging",-1,0});
  if(!e.files[1].writers||!e.files[2].writers)++e.errors;
  e.m.leave();
  e.stage_gates[1]->release();e.stage_gates[2]->release();e.stage_continue.release(32);
  e.finish();e.save();std::cout<<"{\"final\":"<<e.summary(true)<<"}"<<std::endl;
  if(e.errors)throw std::runtime_error("Staged demo integrity failure");
}
int main(int argc, char **argv) {
  try {
    Config c;
    for (int i = 1; i < argc; ++i) {
      std::string a = argv[i];
      if (a == "--test-monitor") {
        monitor_tests();
        return 0;
      }
      if (a == "--live") {
        c.live = true;
        continue;
      }
      if(a=="--events"){c.tracing=true;continue;}
      if(a=="--minimal"){c.minimal=true;continue;}
      if (i + 1 >= argc)
        throw std::runtime_error("Missing option value");
      std::string v = argv[++i];
      if (a == "--mode")
        c.mode = v;
      else if (a == "--granularity")
        c.granularity = v;
      else if (a == "--out")
        c.out = v;
      else if (a == "--trace")
        c.trace = v;
      else if (a == "--pattern")
        c.pattern = v;
      else if (a == "--target")
        c.target = v;
      else if (a == "--files")
        c.files = std::stoi(v);
      else if (a == "--workers")
        c.workers = std::stoi(v);
      else if (a == "--requests")
        c.requests = std::stoi(v);
      else if (a == "--rate")
        c.rate = std::stoi(v);
      else if (a == "--read")
        c.read = std::stoi(v);
      else if (a == "--poll")
        c.poll = std::stoi(v);
      else if (a == "--service")
        c.service = std::stoi(v);
      else if (a == "--bytes")
        c.bytes = std::stoi(v);
      else if (a == "--seed")
        c.seed = std::stoi(v);
      else if(a=="--staged")c.staged=v;
      else if (a == "--duration")
        c.duration = std::stoi(v);
      else
        throw std::runtime_error("Unknown option: " + a);
    }
    if (c.files < 1 || c.files > 64 || c.workers < 1 || c.workers > 64 ||
        c.requests < 0 || c.requests > 100000 || c.rate < 1 ||
        c.rate > 100000 || c.read < 0 || c.read > 100 || c.poll < 1 ||
        c.poll > 1000 || c.service < 0 || c.service > 1000 || c.bytes < 32 ||
        c.bytes > 1048576 || c.duration<0 || c.duration>60000)
      throw std::runtime_error("Configuration outside supported range");
    if (c.mode != "cv" && c.mode != "busy" && c.mode != "poll" &&
        c.mode != "thread")
      throw std::runtime_error("Unknown mode");
    if (c.granularity != "global" && c.granularity != "file" &&
        c.granularity != "operation")
      throw std::runtime_error("Unknown granularity");
    if ((c.pattern != "steady" && c.pattern != "burst") ||
        (c.target != "uniform" && c.target != "hot"))
      throw std::runtime_error("Unknown workload");
    if(!c.staged.empty()){
      if(c.staged!="readers"&&c.staged!="writer")throw std::runtime_error("Unknown staged demo");
      staged_demo(c);return 0;
    }
    auto tasks = trace(c);
    Experiment e(c);
    e.launch();
    // Single producer owns native-thread reaping and all submissions.
    std::atomic<bool> producer_done{false};
    Monitor commands_mutex;
    std::deque<Task> manual;
    std::thread producer([&] {
      size_t i = 0;
      while (!e.producer_stop) {
        commands_mutex.enter();
        auto pending = std::move(manual);
        manual.clear();
        commands_mutex.leave();
        for (auto &t : pending) {
          t.scheduled = e.now();
          e.submit(t);
        }
        if (i < tasks.size() && e.now() >= tasks[i].scheduled) {
          e.submit(tasks[i++]);
          continue;
        }
        if (i == tasks.size() && !c.live && e.now()>=c.duration)
          break;
        if (c.mode == "thread")
          e.reap();
        // Short absolute-deadline slices permit responsive live stop/manual
        // controls.
        auto deadline = e.start + std::chrono::duration_cast<Clock::duration>(
                                      std::chrono::duration<double, std::milli>(
                                          i < tasks.size() ? tasks[i].scheduled
                                                           : e.now() + 2));
        std::this_thread::sleep_until(std::min(deadline, Clock::now() + 2ms));
      }
      producer_done = true;
    });
    std::thread observer;
    if (c.live) {
      observer = std::thread([&] {
        while (e.observing) {
          std::cout << e.snapshot() << std::endl;
          std::this_thread::sleep_for(100ms);
        }
      });
      std::string command;
      uint64_t id = 1000000000;
      while (std::getline(std::cin, command)) {
        if (command == "stop")
          break;
        std::istringstream in(command);
        std::string action;
        int file, write, count;
        if (in >> action >> file >> write >> count && action == "add" &&
            file >= 0 && file < c.files && (write == 0 || write == 1) &&
            count > 0 && count <= 100) {
          commands_mutex.enter();
          for (int i = 0; i < count; ++i)
            manual.push_back({++id, file, bool(write), 0});
          commands_mutex.leave();
        }
      }
      e.producer_stop = true;
    }
    producer.join();
    e.finish();
    e.observing = false;
    if (observer.joinable())
      observer.join();
    e.save();
    if (c.live)
      std::cout << e.snapshot() << std::endl;
    std::cout << "{\"final\":" << e.summary(true) << "}" << std::endl;
    return e.errors || e.rejected ? 2 : 0;
  } catch (const std::exception &ex) {
    std::cerr << ex.what() << '\n';
    return 1;
  }
}
