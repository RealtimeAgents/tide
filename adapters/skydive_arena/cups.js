// Runs before the script of cups.html. It starts the test as the page's own Start does, and reads how it stands off
// the page's own account of it.
(() => {
  let begun = false
  addEventListener("DOMContentLoaded", () => {
    begun = true
    // The page was loaded again, which would begin the test anew.
    if (sessionStorage.getItem("begun")) return
    sessionStorage.setItem("begun", "yes")
    // tide's usual seed stands for the page's official set, the one of the paper; another makes a set of its own.
    if (tideSeed !== 42) Object.assign(L, { seedMode: "custom", customSeed: String(tideSeed) })
    startRun()
  })
  window.standing = () => {
    const rounds = (G.run?.rounds ?? []).map(({ label, outcome, points, rtMs, follow }) => ({ level: label, outcome, score: points, rtMs, follow }))
    return {
      now: document.querySelector("#caption").innerText.replace("\n", " "),
      over: begun && (!G.run || !!G.run.summary),
      score: G.run?.summary?.score,
      rounds_passed: rounds.filter((round) => round.outcome === "correct").length,
      rounds,
    }
  }
})()
