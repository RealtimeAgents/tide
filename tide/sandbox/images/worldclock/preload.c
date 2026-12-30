// worldclock.so: a program's clocks and timed waits follow the world clock (page.h) instead of the
// machine's. `worldclock run` preloads it; the program itself is not changed.
//
// Covered: the calls that the programs and libraries of a desktop image import, but for a few that one
// or two of them do (ftime, getitimer, the timed read-write locks). Not covered, because nothing
// preloaded can: a static program, one that makes system calls itself (Go), one that reads the
// processor's counter. CPU-time clocks and the dates of files stay real.
//
// A wait becomes real waits of at most SLICE_NS, each worked out anew from the page. So a wait that
// is under way follows a new rate, and one that the machine ended while the world stood still goes
// on for the world time that is left.
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <gnu/libc-version.h>
#include <linux/futex.h>
#include <poll.h>
#include <pthread.h>
#include <semaphore.h>
#include <signal.h>
#include <spawn.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/epoll.h>
#include <sys/mman.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <sys/time.h>
#include <sys/timerfd.h>
#include <unistd.h>

#include "page.h"

#define SLICE_NS 50000000LL
#define FOREVER_NS (1000000000LL * 86400 * 365)  // the longest real timeout handed to the kernel
// The C library's own function, behind the one defined here. RTLD_NEXT finds the oldest version of a
// symbol; where the first one worked differently, REAL_SINCE names the version that is meant. Neither
// allocates (dlopen for a handle would): an allocator of the program's own that asks the time while it
// starts, as Chrome's does, would wait for itself. dlsym is defined here too, at the end.
#ifdef __x86_64__
#define SINCE(name, version) dlvsym(RTLD_NEXT, #name, version)
#define DLSYM_VERSION "GLIBC_2.2.5"
#else
#define SINCE(name, version) real_dlsym()(RTLD_NEXT, #name)
#define DLSYM_VERSION "GLIBC_2.17"
#endif
typedef void *look_up(void *, const char *);
static look_up *real_dlsym(void) {
  static look_up *real;
  if (!real) real = dlvsym(RTLD_NEXT, "dlsym", DLSYM_VERSION);
  return real;
}
#define REAL(name)               \
  static __typeof__(name) *real; \
  if (!real) real = real_dlsym()(RTLD_NEXT, #name)
#define REAL_SINCE(name, version) \
  static __typeof__(name) *real;  \
  if (!real) real = SINCE(name, version)

// ---- the clock ----------------------------------------------------------------------------------
static const struct world_page *page;
static struct world_notes *notes;
static const char *library;  // this library's path, once a world's page is mapped
static char mark[4200];      // WORLD_MARK=<dir>: the program may write over its environment
static void find_starts(void);

static int64_t real_ns(clockid_t clock) {
  REAL(clock_gettime);
  struct timespec now;
  real(clock, &now);
  return ns_of(&now);
}

__attribute__((constructor)) static void map_page(void) {
  if (page) return;
  find_starts();
  // Without a page (a program confined to other files) the program runs on the machine's time, and
  // `worldclock status` lists it as unclocked.
  static struct world_page machine = {.rate = 1, .until = NEVER, .hold = NEVER};
  machine.realtime_at_0 = real_ns(CLOCK_REALTIME) - real_ns(CLOCK_MONOTONIC);
  machine.boottime_at_0 = real_ns(CLOCK_BOOTTIME) - real_ns(CLOCK_MONOTONIC);
  machine.raw_at_0 = real_ns(CLOCK_MONOTONIC_RAW) - real_ns(CLOCK_MONOTONIC);
  page = &machine;
  const char *dir = getenv(WORLD_MARK);
  char path[4096];
  if (!dir || (size_t)snprintf(path, sizeof path, "%s/page", dir) >= sizeof path) return;
  int fd = open(path, O_RDWR | O_CLOEXEC);
  if (fd < 0) return;
  void *mapped = mmap(NULL, sizeof *page, PROT_READ, MAP_SHARED, fd, 0);
  void *writable = mmap(NULL, sizeof *notes, PROT_READ | PROT_WRITE, MAP_SHARED, fd, NOTES_AT);
  close(fd);
  if (writable != MAP_FAILED) notes = writable;
  if (mapped == MAP_FAILED) return;
  page = mapped;
  Dl_info self;
  if (dladdr(map_page, &self)) library = self.dli_fname;
  snprintf(mark, sizeof mark, WORLD_MARK "=%s", dir);
}

static int64_t world_now(void) {
  if (!page) map_page();
  for (;;) {
    uint32_t seq = atomic_load_explicit(&page->seq, memory_order_acquire);
    int64_t anchor = page->world_anchor, since = page->real_anchor;
    double rate = page->rate;
    int64_t now = real_ns(CLOCK_MONOTONIC);
    atomic_thread_fence(memory_order_acquire);
    int64_t hold = atomic_load_explicit(&page->hold, memory_order_acquire);
    int64_t world = anchor + (int64_t)(rate * (double)(now - since));
    // The world may have stood still between the two reads: then the page is a new one.
    if (!(seq & 1) && seq == atomic_load_explicit(&page->seq, memory_order_relaxed))
      return world < hold ? world : hold;
  }
}

// The clock's value at world time 0, or -1 for a clock that is not the world's (CPU time).
static int64_t at_0(clockid_t clock) {
  if (!page) map_page();
  switch (clock) {
    case CLOCK_REALTIME: case CLOCK_REALTIME_COARSE: case CLOCK_REALTIME_ALARM: return page->realtime_at_0;
    case CLOCK_MONOTONIC: case CLOCK_MONOTONIC_COARSE: return page->monotonic_at_0;
    case CLOCK_BOOTTIME: case CLOCK_BOOTTIME_ALARM: return page->boottime_at_0;
    case CLOCK_MONOTONIC_RAW: return page->raw_at_0;
    default: return -1;
  }
}

int clock_gettime(clockid_t clock, struct timespec *now) {
  int64_t start = at_0(clock);
  if (start < 0) { REAL(clock_gettime); return real(clock, now); }
  *now = timespec_of(start + world_now());
  return 0;
}

int gettimeofday(struct timeval *restrict now, void *restrict zone) {
  if (zone) memset(zone, 0, sizeof(struct timezone));
  int64_t us = (at_0(CLOCK_REALTIME) + world_now()) / 1000;
  *now = (struct timeval){us / 1000000, us % 1000000};
  return 0;
}

time_t time(time_t *now) {
  time_t s = (at_0(CLOCK_REALTIME) + world_now()) / 1000000000LL;
  if (now) *now = s;
  return s;
}

int timespec_get(struct timespec *now, int base) {
  if (base != TIME_UTC) return 0;
  clock_gettime(CLOCK_REALTIME, now);
  return base;
}

// ---- waiting ------------------------------------------------------------------------------------
// Real ns in which this much world time passes at the present rate.
static int64_t real_span(int64_t world) {
  if (!world) return 0;
  double span = (double)world / page->rate;  // at rate 0: infinite
  return span < FOREVER_NS ? (int64_t)span : FOREVER_NS;
}

// How long to wait now for a world time: 0 once it is reached, at least 1, at most a slice.
static int64_t next_slice(int64_t deadline) {
  int64_t left = deadline - world_now();
  if (left <= 0) return 0;
  int64_t span = real_span(left);
  return span < 1 ? 1 : span < SLICE_NS ? span : SLICE_NS;
}

static int64_t after(int64_t span) {
  int64_t now = world_now();
  return span < NEVER - now ? now + span : NEVER;
}

// A deadline on one of the program's clocks, as world time.
static int64_t deadline_on(clockid_t clock, const struct timespec *t) {
  return t->tv_sec < NEVER / 2000000000LL ? ns_of(t) - at_0(clock) : NEVER;
}

static struct timespec real_deadline(clockid_t clock, int64_t slice) {
  return timespec_of(real_ns(clock) + slice);
}

// Returns 0, or EINTR when a signal handler ran.
static int sleep_until(int64_t deadline) {
  REAL(clock_nanosleep);
  for (int64_t slice; (slice = next_slice(deadline));) {
    struct timespec t = timespec_of(slice);
    int error = real(CLOCK_MONOTONIC, 0, &t, NULL);
    if (error) return error;
  }
  return 0;
}

int clock_nanosleep(clockid_t clock, int flags, const struct timespec *t, struct timespec *left) {
  if (at_0(clock) < 0 || t->tv_nsec < 0 || t->tv_nsec > 999999999 || t->tv_sec < 0) {
    REAL(clock_nanosleep);
    return real(clock, flags, t, left);
  }
  int64_t deadline = flags & TIMER_ABSTIME ? deadline_on(clock, t) : after(ns_of(t));
  int error = sleep_until(deadline);
  if (error == EINTR && left && !(flags & TIMER_ABSTIME)) {
    int64_t rest = deadline - world_now();
    *left = timespec_of(rest > 0 ? rest : 0);
  }
  return error;
}

int nanosleep(const struct timespec *t, struct timespec *left) {
  int error = clock_nanosleep(CLOCK_MONOTONIC, 0, t, left);
  if (error) errno = error;
  return error ? -1 : 0;
}

int usleep(useconds_t us) {
  struct timespec t = timespec_of(us * 1000LL);
  return nanosleep(&t, NULL);
}

unsigned sleep(unsigned s) {
  struct timespec t = {s, 0}, left = {0, 0};
  return nanosleep(&t, &left) ? left.tv_sec + (left.tv_nsec > 0) : 0;
}

// ---- timerfd: a timer that the kernel holds -----------------------------------------------------
// The kernel's timer runs in real time, also while the world stands still. So each one's next expiry
// is kept in world time, and the timers are set again when the page has changed: by the next wait of
// the program (a wait without a timeout is sliced too once there is a timer), before it is told of
// an expiry that has not come yet.
#define TIMERS 4096
static struct held_timer {
  _Atomic int used;
  clockid_t clock;
  int64_t next, interval;  // world ns; next 0: not armed
  uint32_t seq;            // the page the kernel's timer was set by
} timers[TIMERS];
static pthread_mutex_t timers_lock = PTHREAD_MUTEX_INITIALIZER;
static _Atomic int have_timers;
static _Atomic uint32_t timers_seq;

static struct held_timer *timer_of(int fd) {
  return fd >= 0 && fd < TIMERS && atomic_load_explicit(&timers[fd].used, memory_order_relaxed) ? &timers[fd] : NULL;
}

static int arm(int fd, struct held_timer *timer) {
  REAL(timerfd_settime);
  timer->seq = atomic_load(&page->seq);
  struct itimerspec real_time = {{0, 0}, {0, 0}};
  if (timer->next) {
    int64_t left = timer->next - world_now();
    real_time.it_value = timespec_of(left > 0 ? real_span(left) + 1 : 1);
    if (timer->interval) real_time.it_interval = timespec_of(real_span(timer->interval) + 1);
  }
  return real(fd, 0, &real_time, NULL);
}

// Set the timers again if the page has changed since; 1 if so.
static int timers_follow(void) {
  if (!atomic_load_explicit(&have_timers, memory_order_relaxed)) return 0;
  if (atomic_load(&timers_seq) == atomic_load(&page->seq)) return 0;
  int error = errno;
  pthread_mutex_lock(&timers_lock);
  atomic_store(&timers_seq, atomic_load(&page->seq));
  for (int fd = 0; fd < TIMERS; fd++)
    if (timers[fd].used && timers[fd].next && timers[fd].seq != timers_seq) arm(fd, &timers[fd]);
  pthread_mutex_unlock(&timers_lock);
  errno = error;
  return 1;
}

int timerfd_create(int clock, int flags) {
  REAL(timerfd_create);
  int fd = real(clock, flags);
  if (fd >= 0 && fd < TIMERS && at_0(clock) >= 0) {
    pthread_mutex_lock(&timers_lock);
    timers[fd] = (struct held_timer){.used = 1, .clock = clock};
    if (!atomic_exchange(&have_timers, 1)) atomic_store(&timers_seq, atomic_load(&page->seq));
    pthread_mutex_unlock(&timers_lock);
  }
  return fd;
}

int close(int fd) {
  REAL(close);
  struct held_timer *timer = timer_of(fd);
  if (timer) atomic_store(&timer->used, 0);
  return real(fd);
}

static void timer_left(const struct held_timer *timer, struct itimerspec *left) {
  int64_t next = timer->next, now = world_now();
  if (next && next <= now) next = timer->interval ? next + ((now - next) / timer->interval + 1) * timer->interval : 0;
  left->it_value = timespec_of(next ? next - now : 0);
  left->it_interval = timespec_of(timer->interval);
}

int timerfd_gettime(int fd, struct itimerspec *left) {
  struct held_timer *timer = timer_of(fd);
  if (!timer) { REAL(timerfd_gettime); return real(fd, left); }
  pthread_mutex_lock(&timers_lock);
  timer_left(timer, left);
  pthread_mutex_unlock(&timers_lock);
  return 0;
}

int timerfd_settime(int fd, int flags, const struct itimerspec *new, struct itimerspec *old) {
  struct held_timer *timer = timer_of(fd);
  if (!timer) { REAL(timerfd_settime); return real(fd, flags, new, old); }
  pthread_mutex_lock(&timers_lock);
  if (old) timer_left(timer, old);
  int64_t first = ns_of(&new->it_value);
  timer->next = !first ? 0 : flags & TFD_TIMER_ABSTIME ? deadline_on(timer->clock, &new->it_value) : after(first);
  if (first && timer->next <= 0) timer->next = 1;  // a date before world time 0: due
  timer->interval = ns_of(&new->it_interval);
  int result = arm(fd, timer);
  pthread_mutex_unlock(&timers_lock);
  return result;
}

ssize_t read(int fd, void *data, size_t size) {
  REAL(read);
  struct held_timer *timer = timer_of(fd);
  if (!timer || size < 8) return real(fd, data, size);
  int blocking = !(fcntl(fd, F_GETFL) & O_NONBLOCK);
  for (;;) {
    timers_follow();
    struct pollfd ready = {fd, POLLIN, 0};
    if (blocking && poll(&ready, 1, -1) < 0) return -1;
    ssize_t got = real(fd, data, size);
    if (got != 8) return got;
    pthread_mutex_lock(&timers_lock);
    int64_t now = world_now();
    uint64_t expiries = 0;
    if (timer->next && now >= timer->next) {
      expiries = timer->interval ? (now - timer->next) / timer->interval + 1 : 1;
      timer->next = timer->interval ? timer->next + (int64_t)expiries * timer->interval : 0;
    } else if (timer->next) {
      arm(fd, timer);  // the machine's timer ran while the world stood still
    }
    pthread_mutex_unlock(&timers_lock);
    if (expiries) { memcpy(data, &expiries, 8); return 8; }
    if (!blocking) { errno = EAGAIN; return -1; }
  }
}

// ---- waiting for files --------------------------------------------------------------------------
// ppoll in slices until a world time (NEVER: no timeout).
static int poll_until(struct pollfd *files, nfds_t count, int64_t deadline, const sigset_t *mask) {
  REAL(ppoll);
  timers_follow();
  if (deadline == NEVER && !atomic_load_explicit(&have_timers, memory_order_relaxed))
    return real(files, count, NULL, mask);
  for (;;) {
    int64_t slice = next_slice(deadline);
    struct timespec t = timespec_of(slice);
    int ready = real(files, count, &t, mask);
    if (ready < 0) return ready;
    if (timers_follow()) continue;  // the expiry that ended the wait may not have come
    if (ready || !slice) return ready;
  }
}

int poll(struct pollfd *files, nfds_t count, int ms) {
  return poll_until(files, count, ms < 0 ? NEVER : after(ms * 1000000LL), NULL);
}
int __poll_chk(struct pollfd *files, nfds_t count, int ms, size_t size) {
  (void)size;
  return poll(files, count, ms);
}
int ppoll(struct pollfd *files, nfds_t count, const struct timespec *t, const sigset_t *mask) {
  return poll_until(files, count, t ? after(ns_of(t)) : NEVER, mask);
}
int __ppoll_chk(struct pollfd *files, nfds_t count, const struct timespec *t, const sigset_t *mask, size_t size) {
  (void)size;
  return ppoll(files, count, t, mask);
}

static int select_until(int count, fd_set *in, fd_set *out, fd_set *err, int64_t deadline, const sigset_t *mask) {
  REAL(pselect);
  timers_follow();
  if (deadline == NEVER && !atomic_load_explicit(&have_timers, memory_order_relaxed))
    return real(count, in, out, err, NULL, mask);
  // A wait that times out clears the sets: every slice starts from the program's.
  size_t size = count > 0 ? ((size_t)count + 63) / 64 * 8 : 0;
  fd_set *sets[3] = {in, out, err};
  char kept[3][size + 1];
  for (int i = 0; i < 3; i++) if (sets[i]) memcpy(kept[i], sets[i], size);
  for (;;) {
    int64_t slice = next_slice(deadline);
    struct timespec t = timespec_of(slice);
    int ready = real(count, in, out, err, &t, mask);
    if (ready < 0) return ready;
    int follow = timers_follow();
    if (!follow && (ready || !slice)) return ready;
    for (int i = 0; i < 3; i++) if (sets[i]) memcpy(sets[i], kept[i], size);
  }
}

int select(int count, fd_set *restrict in, fd_set *restrict out, fd_set *restrict err, struct timeval *restrict t) {
  int64_t deadline = t ? after(t->tv_sec * 1000000000LL + t->tv_usec * 1000LL) : NEVER;
  int ready = select_until(count, in, out, err, deadline, NULL);
  if (t) {  // Linux leaves the time that is left
    int64_t left = deadline - world_now();
    *t = left > 0 ? (struct timeval){left / 1000000000LL, left % 1000000000LL / 1000} : (struct timeval){0, 0};
  }
  return ready;
}
int pselect(int count, fd_set *restrict in, fd_set *restrict out, fd_set *restrict err,
            const struct timespec *restrict t, const sigset_t *restrict mask) {
  return select_until(count, in, out, err, t ? after(ns_of(t)) : NEVER, mask);
}

// epoll_wait counts in whole ms: wait for the epoll file with ppoll, then take what is there.
static int epoll_until(int epoll, struct epoll_event *events, int count, int64_t deadline, const sigset_t *mask) {
  REAL(epoll_pwait);
  if (deadline == NEVER && !atomic_load_explicit(&have_timers, memory_order_relaxed))
    return real(epoll, events, count, -1, mask);
  for (;;) {
    struct pollfd file = {epoll, POLLIN, 0};
    int ready = poll_until(&file, 1, deadline, mask);
    if (ready < 0) return ready;
    int got = real(epoll, events, count, 0, mask);
    if (got || !ready) return got;
  }
}

int epoll_pwait(int epoll, struct epoll_event *events, int count, int ms, const sigset_t *mask) {
  return epoll_until(epoll, events, count, ms < 0 ? NEVER : after(ms * 1000000LL), mask);
}
int epoll_wait(int epoll, struct epoll_event *events, int count, int ms) {
  return epoll_pwait(epoll, events, count, ms, NULL);
}
int epoll_pwait2(int epoll, struct epoll_event *events, int count, const struct timespec *t, const sigset_t *mask) {
  return epoll_until(epoll, events, count, t ? after(ns_of(t)) : NEVER, mask);
}

// ---- waiting for threads ------------------------------------------------------------------------
// When a slice of a condition wait ends, a signal may have been sent after the kernel gave up the
// wait and before the mutex was taken again: waiting on would lose it. So the time of the last signal
// is kept per condition (by address), and in that case the wait returns 0, a spurious wake-up, as
// POSIX allows. Not more often: some programs take 0 for the event itself (OBS's os_event_timedwait).
//
// On x86-64 glibc has two kinds of conditions, with different layouts: the present ones, and those of
// its first version, which a library that was linked without symbol versions still gets (WSL's Direct3D).
// So each function here exists twice too, under glibc's own versions (preload.map).
#define SIGNAL_MARGIN_NS 5000000LL
#ifdef __x86_64__
#define PRESENT(name) __attribute__((symver(#name "@@GLIBC_2.3.2")))
#define FIRST(name) __attribute__((symver(#name "@GLIBC_2.2.5")))
#define PRESENT_NAME(name, alias) alias
#else
#define PRESENT(name)
#define PRESENT_NAME(name, alias) name
#endif
static _Atomic int64_t last_signal[1024];
static _Atomic int64_t *signal_slot(const pthread_cond_t *cond) { return &last_signal[((uintptr_t)cond >> 4) % 1024]; }

PRESENT(pthread_cond_signal) int PRESENT_NAME(pthread_cond_signal, present_cond_signal)(pthread_cond_t *cond) {
  REAL_SINCE(pthread_cond_signal, "GLIBC_2.3.2");
  atomic_store(signal_slot(cond), real_ns(CLOCK_MONOTONIC));
  return real(cond);
}
PRESENT(pthread_cond_broadcast) int PRESENT_NAME(pthread_cond_broadcast, present_cond_broadcast)(pthread_cond_t *cond) {
  REAL_SINCE(pthread_cond_broadcast, "GLIBC_2.3.2");
  atomic_store(signal_slot(cond), real_ns(CLOCK_MONOTONIC));
  return real(cond);
}

static int wait_present(pthread_cond_t *cond, pthread_mutex_t *mutex, int64_t slice) {
  REAL(pthread_cond_clockwait);
  struct timespec end = real_deadline(CLOCK_MONOTONIC, slice);
  return real(cond, mutex, CLOCK_MONOTONIC, &end);
}

static int cond_wait_until(pthread_cond_t *cond, pthread_mutex_t *mutex, int64_t deadline,
                           int (*wait)(pthread_cond_t *, pthread_mutex_t *, int64_t)) {
  for (;;) {
    int64_t slice = next_slice(deadline), end = real_ns(CLOCK_MONOTONIC) + slice;
    int error = wait(cond, mutex, slice);  // also when the time is up: it lets go of the mutex
    if (error != ETIMEDOUT || !slice) return error;
    if (atomic_load(signal_slot(cond)) > end - SIGNAL_MARGIN_NS) return 0;
  }
}

int pthread_cond_clockwait(pthread_cond_t *cond, pthread_mutex_t *mutex, clockid_t clock, const struct timespec *t) {
  return cond_wait_until(cond, mutex, deadline_on(clock, t), wait_present);
}
PRESENT(pthread_cond_timedwait)
int PRESENT_NAME(pthread_cond_timedwait, present_cond_timedwait)(pthread_cond_t *restrict cond, pthread_mutex_t *restrict mutex,
                                                                 const struct timespec *restrict t) {
  // The clock is an attribute that a condition does not tell: it is the one whose present value is
  // nearer to the deadline. The two are decades apart.
  int64_t by_date = deadline_on(CLOCK_REALTIME, t), by_uptime = deadline_on(CLOCK_MONOTONIC, t), now = world_now();
  int64_t deadline = llabs(by_date - now) < llabs(by_uptime - now) ? by_date : by_uptime;
  return cond_wait_until(cond, mutex, deadline, wait_present);
}

#ifdef __x86_64__
FIRST(pthread_cond_signal) int first_cond_signal(pthread_cond_t *cond) {
  REAL_SINCE(pthread_cond_signal, "GLIBC_2.2.5");
  atomic_store(signal_slot(cond), real_ns(CLOCK_MONOTONIC));
  return real(cond);
}
FIRST(pthread_cond_broadcast) int first_cond_broadcast(pthread_cond_t *cond) {
  REAL_SINCE(pthread_cond_broadcast, "GLIBC_2.2.5");
  atomic_store(signal_slot(cond), real_ns(CLOCK_MONOTONIC));
  return real(cond);
}
static int wait_first(pthread_cond_t *cond, pthread_mutex_t *mutex, int64_t slice) {
  REAL_SINCE(pthread_cond_timedwait, "GLIBC_2.2.5");
  struct timespec end = real_deadline(CLOCK_REALTIME, slice);  // the only clock they know
  return real(cond, mutex, &end);
}
FIRST(pthread_cond_timedwait) int first_cond_timedwait(pthread_cond_t *cond, pthread_mutex_t *mutex, const struct timespec *t) {
  return cond_wait_until(cond, mutex, deadline_on(CLOCK_REALTIME, t), wait_first);
}
#endif

int sem_clockwait(sem_t *restrict sem, clockid_t clock, const struct timespec *restrict t) {
  REAL(sem_clockwait);
  for (int64_t deadline = deadline_on(clock, t);;) {
    int64_t slice = next_slice(deadline);
    struct timespec end = real_deadline(CLOCK_MONOTONIC, slice);
    int result = real(sem, CLOCK_MONOTONIC, &end);
    if (!result || errno != ETIMEDOUT || !slice) return result;
  }
}
int sem_timedwait(sem_t *restrict sem, const struct timespec *restrict t) { return sem_clockwait(sem, CLOCK_REALTIME, t); }

int pthread_mutex_clocklock(pthread_mutex_t *restrict mutex, clockid_t clock, const struct timespec *restrict t) {
  REAL(pthread_mutex_clocklock);
  for (int64_t deadline = deadline_on(clock, t);;) {
    int64_t slice = next_slice(deadline);
    struct timespec end = real_deadline(CLOCK_REALTIME, slice);  // the clock that every kind of mutex takes
    int error = real(mutex, CLOCK_REALTIME, &end);
    if (error != ETIMEDOUT || !slice) return error;
  }
}
int pthread_mutex_timedlock(pthread_mutex_t *restrict mutex, const struct timespec *restrict t) {
  return pthread_mutex_clocklock(mutex, CLOCK_REALTIME, t);
}

int pthread_timedjoin_np(pthread_t thread, void **result, const struct timespec *t) {
  REAL(pthread_timedjoin_np);
  for (int64_t deadline = deadline_on(CLOCK_REALTIME, t);;) {
    int64_t slice = next_slice(deadline);
    struct timespec end = real_deadline(CLOCK_REALTIME, slice);
    int error = real(thread, result, &end);
    if (error != ETIMEDOUT || !slice) return error;
  }
}

int sigtimedwait(const sigset_t *restrict set, siginfo_t *restrict info, const struct timespec *restrict t) {
  REAL(sigtimedwait);
  if (!t) return real(set, info, t);
  for (int64_t deadline = after(ns_of(t));;) {
    int64_t slice = next_slice(deadline);
    struct timespec span = timespec_of(slice);
    uint32_t seq = atomic_load(&page->seq);
    int signal = real(set, info, &span);
    // Standing still and going on interrupts this call: that is no signal of the program's.
    if (signal < 0 && errno == EINTR && seq != atomic_load(&page->seq)) continue;
    if (signal >= 0 || errno != EAGAIN || !slice) return signal;
  }
}

// GLib, GStreamer, Qt and libstdc++ wait on futexes through syscall().
static long futex_wait(uint32_t *word, int op, uint32_t value, const struct timespec *t, uint32_t bits) {
  REAL(syscall);
  int absolute = (op & FUTEX_CMD_MASK) == FUTEX_WAIT_BITSET;
  int64_t deadline = absolute ? deadline_on(op & FUTEX_CLOCK_REALTIME ? CLOCK_REALTIME : CLOCK_MONOTONIC, t) : after(ns_of(t));
  int wait = FUTEX_WAIT_BITSET | (op & FUTEX_PRIVATE_FLAG);
  for (;;) {
    int64_t slice = next_slice(deadline);
    struct timespec end = real_deadline(CLOCK_MONOTONIC, slice);
    long result = real(SYS_futex, word, wait, value, &end, NULL, absolute ? bits : FUTEX_BITSET_MATCH_ANY);
    if (!result || errno != ETIMEDOUT || !slice) return result;
  }
}

long syscall(long number, ...) {
  REAL(syscall);
  va_list list;
  va_start(list, number);
  long a[6];
  for (int i = 0; i < 6; i++) a[i] = va_arg(list, long);
  va_end(list);
  int error;
  switch (number) {
    case SYS_futex: {
      int command = (int)a[1] & FUTEX_CMD_MASK;
      if ((command == FUTEX_WAIT || command == FUTEX_WAIT_BITSET) && a[3])
        return futex_wait((uint32_t *)a[0], (int)a[1], (uint32_t)a[2], (const struct timespec *)a[3], (uint32_t)a[5]);
      break;
    }
    case SYS_clock_gettime: return clock_gettime((clockid_t)a[0], (struct timespec *)a[1]);
    case SYS_nanosleep: return nanosleep((const struct timespec *)a[0], (struct timespec *)a[1]);
    case SYS_clock_nanosleep:
      error = clock_nanosleep((clockid_t)a[0], (int)a[1], (const struct timespec *)a[2], (struct timespec *)a[3]);
      if (error) errno = error;
      return error ? -1 : 0;
  }
  return real(number, a[0], a[1], a[2], a[3], a[4], a[5]);
}

// ---- timers that end in a signal, and a socket's timeouts ---------------------------------------
// Turned into real time when they are set. They do not follow a later change: after a time in which
// the world stood still they come early by it, and a receive with a timeout ends with EINTR.
// `worldclock status` names the processes that set one.
static void note_real_timer(void) {
  if (!page) map_page();
  int32_t pid = getpid();
  for (int i = 0; notes && i < NOTES; i++) {
    int32_t found = 0;
    if (atomic_compare_exchange_strong(&notes->real_timers[i], &found, pid) || found == pid) return;
  }
}

int timer_settime(timer_t timer, int flags, const struct itimerspec *new, struct itimerspec *old) {
  REAL_SINCE(timer_settime, "GLIBC_2.3.3");
  if (ns_of(&new->it_value)) note_real_timer();
  if (flags & TIMER_ABSTIME) return real(timer, flags, new, old);  // the timer does not tell its clock
  struct itimerspec span = {timespec_of(real_span(ns_of(&new->it_interval))), timespec_of(real_span(ns_of(&new->it_value)))};
  return real(timer, flags, &span, old);
}

static struct timeval real_timeval(const struct timeval *t) {
  if (t->tv_sec || t->tv_usec) note_real_timer();
  int64_t us = real_span(t->tv_sec * 1000000000LL + t->tv_usec * 1000LL) / 1000;
  if (!us && (t->tv_sec || t->tv_usec)) us = 1;  // 0 would switch it off
  return (struct timeval){us / 1000000, us % 1000000};
}

int setitimer(__itimer_which_t which, const struct itimerval *restrict new, struct itimerval *restrict old) {
  static int (*real)(__itimer_which_t, const struct itimerval *, struct itimerval *);
  if (!real) real = real_dlsym()(RTLD_NEXT, "setitimer");
  if (which != ITIMER_REAL || !new) return real(which, new, old);
  struct itimerval span = {real_timeval(&new->it_interval), real_timeval(&new->it_value)};
  return real(which, &span, old);
}

unsigned alarm(unsigned s) {
  struct itimerval new = {{0, 0}, {s, 0}}, old = {{0, 0}, {0, 0}};
  setitimer(ITIMER_REAL, &new, &old);
  double left = ((double)old.it_value.tv_sec + old.it_value.tv_usec / 1e6) * page->rate;
  return (unsigned)left + (left > (unsigned)left);
}

int setsockopt(int fd, int level, int option, const void *value, socklen_t size) {
  REAL(setsockopt);
  if (level != SOL_SOCKET || (option != SO_RCVTIMEO && option != SO_SNDTIMEO) || size < sizeof(struct timeval))
    return real(fd, level, option, value, size);
  struct timeval span = real_timeval(value);
  return real(fd, level, option, &span, sizeof span);
}

// ---- the programs that it starts ----------------------------------------------------------------
// A program may give those that it starts another environment (VS Code takes LD_PRELOAD out of it for
// its helpers and its terminal), and they would run on the machine's time. So the library's variables
// are put back, the way LLVM's scan-build does it (scan-build-py/lib/libear/ear.c), but on the stack:
// malloc may be locked for good in the child of a program with threads, and so may dlsym.
static int (*real_execve)(const char *, char *const[], char *const[]);
static int (*real_execvpe)(const char *, char *const[], char *const[]);
static __typeof__(posix_spawn) *real_posix_spawn, *real_posix_spawnp;
static void find_starts(void) {
  real_execve = real_dlsym()(RTLD_NEXT, "execve");
  real_execvpe = real_dlsym()(RTLD_NEXT, "execvpe");
  real_posix_spawn = SINCE(posix_spawn, "GLIBC_2.15");
  real_posix_spawnp = SINCE(posix_spawnp, "GLIBC_2.15");
}

// `env` with what is missing of the two variables, in the caller's `list` and `preload`.
static char *const *in_world(char *const *env, char **list, char *preload) {
  if (!page) map_page();  // started from a library that was initialised before this one
  if (!library) return env;
  const char *others = "";
  int marked = 0, n = 0;
  for (; env && *env; env++) {
    if (!strncmp(*env, "LD_PRELOAD=", 11) && !strstr(*env, library)) { others = *env + 11; continue; }
    if (!strncmp(*env, "LD_PRELOAD=", 11)) preload = NULL;
    marked |= !strncmp(*env, WORLD_MARK "=", sizeof WORLD_MARK);
    list[n++] = *env;
  }
  if (preload) {
    snprintf(preload, sizeof mark * 2, "LD_PRELOAD=%s %s", library, others);
    list[n++] = preload;
  }
  if (!marked) list[n++] = mark;
  list[n] = NULL;
  return list;
}

static size_t length(char *const *list) {
  size_t n = 0;
  while (list && list[n]) n++;
  return n;
}
#define PUT_BACK(env)                                     \
  char *list[length(env) + 3], preload[sizeof mark * 2]; \
  char *const *in = in_world(env, list, preload)

int execve(const char *path, char *const argv[], char *const env[]) {
  PUT_BACK(env);
  return real_execve(path, argv, in);
}
int execv(const char *path, char *const argv[]) { return execve(path, argv, environ); }

int execvpe(const char *file, char *const argv[], char *const env[]) {
  PUT_BACK(env);
  return real_execvpe(file, argv, in);
}
int execvp(const char *file, char *const argv[]) { return execvpe(file, argv, environ); }

// The arguments up to the NULL that ends them, as `argv`; `rest` is then behind it.
#define ARGUMENTS(first)                                                                      \
  va_list rest;                                                                               \
  va_start(rest, first);                                                                      \
  size_t count = 0;                                                                           \
  for (const char *next = first; next; next = va_arg(rest, const char *)) count++;            \
  va_end(rest);                                                                               \
  char *argv[count + 1];                                                                      \
  argv[0] = (char *)first;                                                                    \
  va_start(rest, first);                                                                      \
  for (size_t i = 1; i <= count; i++) argv[i] = va_arg(rest, char *)

int execl(const char *path, const char *first, ...) {
  ARGUMENTS(first);
  va_end(rest);
  return execve(path, argv, environ);
}
int execlp(const char *file, const char *first, ...) {
  ARGUMENTS(first);
  va_end(rest);
  return execvpe(file, argv, environ);
}
int execle(const char *path, const char *first, ...) {
  ARGUMENTS(first);
  char *const *env = va_arg(rest, char *const *);
  va_end(rest);
  return execve(path, argv, env);
}

int posix_spawn(pid_t *restrict pid, const char *restrict path, const posix_spawn_file_actions_t *actions,
                const posix_spawnattr_t *restrict attributes, char *const argv[restrict], char *const env[restrict]) {
  PUT_BACK(env);
  return real_posix_spawn(pid, path, actions, attributes, argv, in);
}
int posix_spawnp(pid_t *restrict pid, const char *restrict file, const posix_spawn_file_actions_t *actions,
                 const posix_spawnattr_t *restrict attributes, char *const argv[restrict], char *const env[restrict]) {
  PUT_BACK(env);
  return real_posix_spawnp(pid, file, actions, attributes, argv, in);
}

// ---- looking a function up by its name ----------------------------------------------------------
// A program may look the C library's functions up itself, as Java's virtual machine does with the clock,
// and so pass by the ones here. It gets what a linked call gets.
static const void *object_of(const void *address) {
  Dl_info info;
  return dladdr(address, &info) ? info.dli_fbase : NULL;
}

void *dlsym(void *restrict handle, const char *restrict name) {
  // A jump and not a call (gcc -O2): RTLD_NEXT means the object after the one that calls.
  if (handle == RTLD_NEXT || handle == RTLD_DEFAULT) return real_dlsym()(handle, name);
  void *found = real_dlsym()(handle, name);
  if (!found || object_of(found) != object_of(gnu_get_libc_version)) return found;
  void *linked = real_dlsym()(RTLD_DEFAULT, name);
  return object_of(linked) == object_of(&page) ? linked : found;
}
