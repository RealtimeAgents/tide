// The world clock's shared page: the one place where a program's time is defined.
//
//   world time = world_anchor + rate * (CLOCK_MONOTONIC now - real_anchor), in ns since `init`
//   what a program reads = the clock's real value at `init` + world time, and never past `hold`
//
// Only the worldclock command writes it (all but the notes), and all but `hold` only while every
// program of the world stands still, so a program never sees a clock that jumps or goes back. seq grows
// by two with every change.
#pragma once
#include <stdatomic.h>
#include <stdint.h>
#include <time.h>

#define WORLD_DIR "/tmp/worldclock"
#define WORLD_DIR_VAR "WORLDCLOCK_DIR"  // names another directory to the command
#define WORLD_MARK "WORLDCLOCK_WORLD"   // set by `run`: the directory of the world a process is in
#define NEVER INT64_MAX

struct world_page {
  _Atomic uint32_t seq;  // odd while the page is being written
  uint32_t frozen;       // 1: world time stands at world_anchor
  int64_t real_anchor;
  int64_t world_anchor;
  double rate;
  int64_t until;          // world time at which the command freezes the world, or NEVER
  int64_t monotonic_at_0;  // the clocks at world time 0
  int64_t realtime_at_0;
  int64_t boottime_at_0;
  int64_t raw_at_0;
  // Where every program's clock stops by itself: at `until`, or where a command is about to stop the
  // world. Stopping an application of many processes takes milliseconds; so all of them stop at one time.
  _Atomic int64_t hold;
};

// Behind it in the same file, the one part that programs write: the processes that armed a timer which
// runs on the machine's clock (preload.c, "timers that end in a signal").
#define NOTES_AT 65536  // a multiple of every page size
#define NOTES 1024
struct world_notes {
  _Atomic int32_t real_timers[NOTES];  // process ids, from the front; 0: free
};

static inline int64_t ns_of(const struct timespec *t) { return t->tv_sec * 1000000000LL + t->tv_nsec; }
static inline struct timespec timespec_of(int64_t ns) {
  return (struct timespec){ns / 1000000000LL, ns % 1000000000LL};
}
