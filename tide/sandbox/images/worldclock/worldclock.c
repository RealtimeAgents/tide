// worldclock: one world of programs on a clock of its own (page.h), which this command sets, stops
// and moves. The programs know nothing of it: worldclock.so answers their clock and timed waits.
//
//   worldclock init RATE [--frozen]   make the world; one left there is ended first
//   worldclock run -- COMMAND...      become COMMAND, in the world (its children are in it too)
//   worldclock freeze                 returns once every process of the world stands still
//   worldclock thaw [--until S]       run on; with --until freeze again when world time reaches S
//   worldclock wait                   returns when the world stands still after an --until
//   worldclock rate R                 from now on; 0: the programs run, their time stands
//   worldclock status                 one line of JSON
//
// Processes are stopped with SIGSTOP, which needs no rights and works in every sandbox. A process
// belongs to the world by the variable WORLDCLOCK_WORLD it was started with, or by its parent.
// Start `run` in a session of its own (setsid): Linux lets a stopped process group run on when whoever
// started it dies.
#define _GNU_SOURCE
#include <ctype.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

#include "page.h"

#ifndef LIBRARY
#define LIBRARY "/usr/local/lib/worldclock.so"
#endif
#define MAX_PROCESSES 4096
#define HOLD_AHEAD_NS 1000000LL
#define LOOK_AHEAD_NS 20000000LL  // before an --until the processes are listed, to stop them at once

struct process { pid_t pid, parent; char state; int member; };
struct members { int count; pid_t pid[MAX_PROCESSES]; };

static const char *dir;
static struct world_page *page;

static void die(const char *what) {
  fprintf(stderr, "worldclock: %s%s%s\n", what, errno ? ": " : "", errno ? strerror(errno) : "");
  exit(1);
}

static int64_t real_now(void) {
  struct timespec t;
  clock_gettime(CLOCK_MONOTONIC, &t);
  return ns_of(&t);
}
static int64_t reading(clockid_t clock) {
  struct timespec t;
  clock_gettime(clock, &t);
  return ns_of(&t);
}
static void pause_ns(int64_t ns) {
  struct timespec t = timespec_of(ns);
  nanosleep(&t, NULL);
}

static int64_t world_at(int64_t real) {
  int64_t world = page->world_anchor + (int64_t)(page->rate * (double)(real - page->real_anchor));
  return page->frozen ? page->world_anchor : world < page->hold ? world : page->hold;
}

static const char *path_of(const char *name) {
  static char path[4096];
  snprintf(path, sizeof path, "%s/%s", dir, name);
  return path;
}

// One command at a time changes the world; the lock goes with the process.
static int lock_world(void) {
  int fd = open(path_of("lock"), O_RDWR | O_CREAT | O_CLOEXEC, 0600);
  if (fd < 0 || flock(fd, LOCK_EX)) die("cannot lock the world");
  return fd;
}

static void open_page(void) {
  int fd = open(path_of("page"), O_RDWR | O_CLOEXEC);
  if (fd < 0) { errno = 0; die("there is no world: run `worldclock init RATE` first"); }
  page = mmap(NULL, sizeof *page, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
  if (page == MAP_FAILED) die("cannot map the page");
  close(fd);
}

// ---- the processes of the world -----------------------------------------------------------------
static size_t read_proc(pid_t pid, const char *name, char *data, size_t size) {
  char path[64];
  snprintf(path, sizeof path, "/proc/%d/%s", pid, name);
  data[0] = 0;  // what cannot be read is empty, not what `data` held of the process before
  int fd = open(path, O_RDONLY | O_CLOEXEC);
  if (fd < 0) return 0;
  size_t got = 0;
  for (ssize_t n; got < size - 1 && (n = read(fd, data + got, size - 1 - got)) > 0;) got += n;
  close(fd);
  data[got] = 0;
  return got;
}

static int started_in_world(pid_t pid) {
  static char data[1 << 18];
  char mark[4200];
  snprintf(mark, sizeof mark, WORLD_MARK "=%s", dir);
  size_t size = read_proc(pid, "environ", data, sizeof data);
  for (size_t at = 0; at < size; at += strlen(data + at) + 1)
    if (!strcmp(data + at, mark)) return 1;
  return 0;
}

// The library and the world's page: this command has only the page.
static int runs_on_page(pid_t pid) {
  static char maps[1 << 21];
  read_proc(pid, "maps", maps, sizeof maps);
  return strstr(maps, LIBRARY) && strstr(maps, path_of("page"));
}

// A process is in the world if it was started with the world's mark, has the world's page mapped (some
// programs, Chrome for one, write their title over their environment), or is the child of one that is.
static void list_members(struct members *members) {
  static struct process all[MAX_PROCESSES];
  int count = 0;
  DIR *proc = opendir("/proc");
  if (!proc) die("cannot read /proc");
  for (struct dirent *entry; (entry = readdir(proc)) && count < MAX_PROCESSES;) {
    if (!isdigit(entry->d_name[0])) continue;
    pid_t pid = atoi(entry->d_name);
    char stat[1024];
    if (pid == getpid() || !read_proc(pid, "stat", stat, sizeof stat)) continue;
    // Never the first process, whose descendants are all the others, nor another user's.
    struct stat owner;
    if (pid == 1 || fstatat(dirfd(proc), entry->d_name, &owner, 0) || owner.st_uid != getuid()) continue;
    struct process *p = &all[count++];
    p->pid = pid;
    sscanf(strrchr(stat, ')') + 2, "%c %d", &p->state, &p->parent);
    p->member = p->state != 'Z' && (started_in_world(pid) || runs_on_page(pid));
  }
  closedir(proc);
  for (int again = 1; again;) {  // a child that was given another environment
    again = 0;
    for (int i = 0; i < count; i++) {
      if (all[i].member || all[i].state == 'Z') continue;
      for (int j = 0; j < count; j++)
        if (all[j].member && all[j].pid == all[i].parent) { all[i].member = again = 1; break; }
    }
  }
  members->count = 0;
  for (int i = 0; i < count; i++)
    if (all[i].member) members->pid[members->count++] = all[i].pid;
}

// Whether every thread of the process stands still (or the process is gone).
static int stands_still(pid_t pid) {
  char path[64], stat[1024];
  snprintf(path, sizeof path, "/proc/%d/task", pid);
  DIR *tasks = opendir(path);
  if (!tasks) return 1;
  int still = 1;
  for (struct dirent *entry; still && (entry = readdir(tasks));) {
    if (!isdigit(entry->d_name[0])) continue;
    char name[300];
    snprintf(name, sizeof name, "task/%s/stat", entry->d_name);
    if (!read_proc(pid, name, stat, sizeof stat)) continue;
    char state = strrchr(stat, ')')[2];
    still = state == 'T' || state == 't' || state == 'Z' || state == 'X';
  }
  closedir(tasks);
  return still;
}

// ---- moving the world ---------------------------------------------------------------------------
static void write_page(int64_t real, int64_t world, double rate, int frozen, int64_t until) {
  atomic_fetch_add(&page->seq, 1);
  page->real_anchor = real;
  page->world_anchor = world;
  page->rate = rate;
  page->frozen = frozen;
  page->until = page->hold = until;
  atomic_fetch_add(&page->seq, 1);
}

// Stop everything, beginning with the listed ones, and return the moment when the last one stopped.
// One after the other, parents before their children (ids grow from parent to child), and thaw goes the
// other way round: a shell that watches its jobs then never sees one of them stopped.
static int64_t stop_all(struct members *members) {
  static struct members stopped;
  int64_t still = 0;
  // A little ahead: no program may have read a later time already.
  int64_t hold = world_at(real_now() + HOLD_AHEAD_NS);
  if (hold < page->hold) page->hold = hold;
  stopped.count = 0;
  for (;;) {
    int found = 0;
    for (int i = 0; i < members->count; i++) {
      pid_t pid = members->pid[i];
      int known = 0;
      for (int j = 0; j < stopped.count; j++) known |= stopped.pid[j] == pid;
      if (known) continue;
      kill(pid, SIGSTOP);
      while (!stands_still(pid)) pause_ns(20000);
      stopped.pid[stopped.count++] = pid;
      found = 1;
    }
    if (found || !still) still = real_now();
    else break;  // the last look found no child that a process started before it stopped
    list_members(members);
  }
  return still;
}

static void go_on(const struct members *members) {
  for (int i = members->count; i--;) kill(members->pid[i], SIGCONT);
}

static void freeze(struct members *members) {
  int64_t still = stop_all(members);
  write_page(still, world_at(still), page->rate, 1, NEVER);
}

static void thaw(struct members *members, int64_t until) {
  write_page(real_now(), page->world_anchor, page->rate, 0, until);
  go_on(members);
}

// Runs on by itself after `thaw --until`: freezes the world at that time, unless another command has
// frozen it or given it another time meanwhile.
static void freeze_at(int64_t until, struct members *members) {
  if (daemon(0, 0)) die("cannot go to the background");
  for (;;) {
    if (page->until != until) return;
    int64_t left = until - world_at(real_now());
    double span = left / page->rate;
    if (span <= LOOK_AHEAD_NS) break;
    pause_ns(span < 100000000.0 ? (int64_t)span - LOOK_AHEAD_NS / 2 : 50000000);
  }
  list_members(members);
  for (int64_t left; page->until == until && (left = until - world_at(real_now())) > 0;) {
    double span = left / page->rate;
    pause_ns(span < 10000000.0 ? (int64_t)span + 1 : 10000000);
  }
  lock_world();
  if (page->until == until && !page->frozen) freeze(members);
}

// ---- the commands -------------------------------------------------------------------------------
static double number(const char *text, const char *what) {
  char *end;
  double value = text ? strtod(text, &end) : -1;
  if (!text || end == text || *end || !(value >= 0) || value > 1e9) { errno = 0; die(what); }
  return value;
}

static void init(double rate, int frozen) {
  static struct members members;
  if (mkdir(dir, 0700) && errno != EEXIST) die("cannot make the world's directory");
  lock_world();
  for (list_members(&members); members.count; list_members(&members)) {
    for (int i = 0; i < members.count; i++) kill(members.pid[i], SIGKILL);
    pause_ns(1000000);
  }
  char fresh[4200];
  snprintf(fresh, sizeof fresh, "%s/page.new", dir);
  int fd = open(fresh, O_RDWR | O_CREAT | O_TRUNC | O_CLOEXEC, 0600);
  if (fd < 0 || ftruncate(fd, NOTES_AT + sizeof(struct world_notes))) die("cannot write the page");
  page = mmap(NULL, sizeof *page, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
  if (page == MAP_FAILED) die("cannot map the page");
  page->monotonic_at_0 = reading(CLOCK_MONOTONIC);
  page->realtime_at_0 = reading(CLOCK_REALTIME);
  page->boottime_at_0 = reading(CLOCK_BOOTTIME);
  page->raw_at_0 = reading(CLOCK_MONOTONIC_RAW);
  write_page(page->monotonic_at_0, 0, rate, frozen, NEVER);
  if (rename(fresh, path_of("page"))) die("cannot write the page");
}

// Two steps, so that the process carries the world's mark before it looks whether the world stands:
// a freeze from then on finds it.
static void run(char **command) {
  setenv(WORLD_MARK, dir, 1);
  char *entering[1024] = {"worldclock", "enter"};
  int n = 2;
  for (; command[n - 2] && n < 1023; n++) entering[n] = command[n - 2];
  if (command[n - 2]) { errno = E2BIG; die("run"); }
  execv("/proc/self/exe", entering);
  die("run");
}
static void enter(char **command) {
  while (page->frozen) pause_ns(1000000);
  const char *others = getenv("LD_PRELOAD");
  char preload[8192];
  snprintf(preload, sizeof preload, "%s%s%s", LIBRARY, others ? " " : "", others ? others : "");
  setenv("LD_PRELOAD", preload, 1);
  execvp(command[0], command);
  die(command[0]);
}

// Started over half a second ago and still without the page: not one that is just being loaded.
static int unclocked(pid_t pid, int64_t at) {
  char stat[1024];
  if (!read_proc(pid, "stat", stat, sizeof stat)) return 0;
  unsigned long long start = 0;
  sscanf(strrchr(stat, ')') + 2, "%*c %*d %*d %*d %*d %*d %*u %*u %*u %*u %*u %*u %*u %*d %*d %*d %*d %*d %*d %llu", &start);
  int64_t boot_offset = reading(CLOCK_BOOTTIME) - real_now();
  if (at - ((int64_t)start * 10000000LL - boot_offset) < 500000000LL) return 0;
  return !runs_on_page(pid);
}

static void print_process(pid_t pid, const char **comma) {
  char name[64];
  read_proc(pid, "comm", name, sizeof name);
  name[strcspn(name, "\n")] = 0;
  for (char *c = name; *c; c++) if (*c == '"' || *c == '\\' || iscntrl(*c)) *c = '?';
  printf("%s{\"pid\": %d, \"name\": \"%s\"}", *comma, pid, name);
  *comma = ", ";
}

static void status(void) {
  static struct members members;
  static struct world_notes notes;
  int fd = open(path_of("page"), O_RDONLY | O_CLOEXEC);
  if (pread(fd, &notes, sizeof notes, NOTES_AT) != sizeof notes) die("cannot read the page");
  list_members(&members);
  int64_t now = real_now();
  printf("{\"world_s\": %.6f, \"rate\": %.9g, \"frozen\": %s, \"real_monotonic_s\": %.6f, \"unix_s_at_0\": %.6f, \"pids\": [",
         world_at(now) / 1e9, page->rate, page->frozen ? "true" : "false", now / 1e9, page->realtime_at_0 / 1e9);
  for (int i = 0; i < members.count; i++) printf("%s%d", i ? ", " : "", members.pid[i]);
  printf("], \"unclocked\": [");
  const char *comma = "";
  for (int i = 0; i < members.count; i++)
    if (unclocked(members.pid[i], page->frozen ? page->real_anchor : now)) print_process(members.pid[i], &comma);
  // Living processes that armed a timer of the machine's: after a freeze it comes early by the frozen time.
  printf("], \"real_timers\": [");
  comma = "";
  for (int i = 0; i < members.count; i++)
    for (int j = 0; j < NOTES && notes.real_timers[j]; j++)
      if (notes.real_timers[j] == members.pid[i]) print_process(members.pid[i], &comma);
  printf("]}\n");
}

int main(int argc, char **argv) {
  static struct members members;
  const char *command = argc > 1 ? argv[1] : "";
  dir = getenv(WORLD_DIR_VAR) ? getenv(WORLD_DIR_VAR) : WORLD_DIR;
  if (!strcmp(command, "init")) {
    init(number(argc > 2 ? argv[2] : NULL, "init RATE [--frozen]"), argc > 3 && !strcmp(argv[3], "--frozen"));
    return 0;
  }
  open_page();
  if (!strcmp(command, "run") && argc > 2) run(argv + 2 + !strcmp(argv[2], "--"));
  if (!strcmp(command, "enter") && argc > 2) enter(argv + 2);
  if (!strcmp(command, "status")) { status(); return 0; }
  if (!strcmp(command, "wait")) {
    while (!page->frozen) {
      if (page->until == NEVER && !page->frozen) { errno = 0; die("wait: the world runs on without an --until"); }
      pause_ns(500000);
    }
    return 0;
  }
  if (!strcmp(command, "freeze")) {
    list_members(&members);
    lock_world();
    if (!page->frozen) freeze(&members);
    return 0;
  }
  if (!strcmp(command, "thaw")) {
    int64_t until = NEVER;
    if (argc > 2) {
      if (strcmp(argv[2], "--until")) { errno = 0; die("thaw [--until S]"); }
      until = (int64_t)(number(argc > 3 ? argv[3] : NULL, "thaw --until S") * 1e9);
    }
    int lock = lock_world();
    if (!page->frozen || until <= page->world_anchor) return 0;
    list_members(&members);
    thaw(&members, until);
    close(lock);
    if (until != NEVER) freeze_at(until, &members);
    return 0;
  }
  if (!strcmp(command, "rate")) {
    double rate = number(argc > 2 ? argv[2] : NULL, "rate R");
    list_members(&members);
    lock_world();
    if (page->frozen) {
      write_page(page->real_anchor, page->world_anchor, rate, 1, NEVER);
    } else {
      // Not a freeze: whoever waits for an --until goes on waiting for it.
      int64_t world = world_at(stop_all(&members));
      write_page(real_now(), world, rate, 0, page->until);
      go_on(&members);
    }
    return 0;
  }
  errno = 0;
  die("init RATE [--frozen] | run -- COMMAND | freeze | thaw [--until S] | wait | rate R | status");
}
