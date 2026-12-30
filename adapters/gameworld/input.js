// The keyboard and the mouse as GameWorld gives them to a game.
((keys, clicks) => {
  // Its browser is driven by Playwright, which lets every page believe that it always has the focus. Some
  // games take no keys, or stand still, until they have it.
  document.hasFocus = () => true
  addEventListener("blur", event => event.target == window && event.stopImmediatePropagation(), true)

  // It carries out only what the game's file in its catalogue allows (env/action_executor.py): these keys, and
  // the mouse's buttons and wheel or not. So nobody can stop a game with its pause key and think. What the
  // game's scripts send themselves passes.
  const stop = event => { event.stopImmediatePropagation(); event.preventDefault() }
  const name = key => key == " " ? "Space" : key.length == 1 ? key.toLowerCase() : key
  for (const kind of ["keydown", "keypress", "keyup"])
    addEventListener(kind, event => event.isTrusted && !keys.includes(name(event.key)) && stop(event), true)
  const mouse = ["pointerdown", "pointerup", "mousedown", "mouseup", "click", "dblclick", "auxclick", "contextmenu", "wheel"]
  for (const kind of clicks ? [] : mouse)
    addEventListener(kind, event => event.isTrusted && stop(event), { capture: true, passive: false })
})
