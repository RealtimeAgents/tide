// Runs before the scripts of index.html, for the twelve games in it. It starts the test by the page's own settings
// and its own button, and reads how it stands off what the page shows and off the record it keeps.
(() => {
  const all = (selector, from = document) => [...from.querySelectorAll(selector)]
  const text = (selector, from) => all(selector, from)[0]?.textContent
  let begun = false
  addEventListener("DOMContentLoaded", () => {
    begun = true
    // The page was loaded again, which would begin the test anew.
    if (sessionStorage.getItem("begun")) return
    sessionStorage.setItem("begun", "yes")
    const press = (selector) => all(selector)[0].click()
    press("#choose")
    press("#role [data-value=agent]")
    // tide's usual seed stands for the page's official set, the one of the paper; another makes a set of its own.
    if (tideSeed !== 42) {
      press("#seedMode [data-value=custom]")
      all("#seed")[0].value = tideSeed
    }
    press("#save")
    press("#start")
  })
  window.standing = () => {
    // It keeps a record only of a test that was played to its end, with no round void.
    const [kept] = JSON.parse(localStorage.getItem("lca.2.history") ?? "[]")
    const rounds = all(".levels details").map((round) => ({
      level: text("summary span", round), // such as "L1　Passed"
      score: text("summary b", round), // "—" for a round that is void
      ...Object.fromEntries(all(".metric", round).map((one) => [text("span", one), text("b", one)])),
    }))
    return {
      now: all(".playinfo, .result")[0]?.innerText.split("\n").slice(0, 3).join(" "),
      over: begun && !all(".playinfo, #count").length, // neither in a level nor in the pause before the next
      score: kept?.score,
      rounds_passed: rounds.filter((round) => /Passed$|　通过$/.test(round.level)).length,
      rounds,
    }
  }
})()
