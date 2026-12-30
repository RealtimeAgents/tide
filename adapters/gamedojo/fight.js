// Runs before the page's own scripts, with tideSeed from held_page.py and FIGHT = {id, tier, mouse} from the adapter.
// The game's rules, its loop and its keys stay the page's own. What this does instead of a person: it chooses the
// fight and presses Start, shows the game's picture alone and as large as it fits, and takes away what stops the
// fight or begins another.
(({ id, tier, mouse }) => {
  const $ = (which) => document.querySelector(which);
  // The fight, by the names of the original's snapshot; before its first moment nothing is done.
  let state = () => ({ outcome: null, t: 0, player_hp: null, boss_hp: 1, boss_max_hp: 1 });
  const begun = performance.now();
  let ended;

  // For the grade. `behind_s`: how much the game's clock is behind that on the wall, as it is when a frame takes
  // longer than the tenth of a second that the page makes up for, or when the page fails.
  window.fight = () => {
    const now = state();
    ended ??= now.outcome && performance.now();
    return { ...now, behind_s: ((ended || performance.now()) - begun) / 1000 - now.t };
  };
  const over = () => Boolean(state().outcome);

  // The page pauses at Escape, at P and when its window is left. No fight of the original's waits like that.
  // After its end a key or a click would begin another.
  const held = new Set();
  const first = (kind, what) => addEventListener(kind, what, true);
  const swallow = (event) => {
    event.preventDefault();
    event.stopImmediatePropagation();
  };
  first("keydown", (event) => {
    if (over() || event.code === "Escape" || event.code === "KeyP") swallow(event);
    else held.add(event.code);
  });
  first("keyup", (event) => held.delete(event.code));
  first("blur", (event) => {
    if (event.target !== window) return;
    swallow(event);
    for (const code of held) dispatchEvent(new KeyboardEvent("keyup", { code }));
    held.clear();
  });
  first("visibilitychange", swallow);
  for (const kind of ["pointerdown", "mousedown", "click"]) first(kind, (event) => over() && swallow(event));
  // A double click locks the pointer or fills the screen, and in some games so does a click. Actions that name a
  // place on the screen then lead nowhere. Without it these pages turn the view by dragging, as they say.
  first("dblclick", swallow);
  Element.prototype.requestPointerLock = undefined;

  addEventListener("DOMContentLoaded", () => {
    const canvas = $("canvas");
    document.body.append(canvas);
    document.head.insertAdjacentHTML("beforeend", `<style>
      body { overflow: hidden !important; background: #000 !important }
      body > :not(canvas) { display: none !important }
      body > canvas { position: fixed !important; inset: 0; margin: auto !important; outline: none !important;
        width: min(100vw, 100vh * 854 / 480) !important; height: auto !important; aspect-ratio: 854 / 480 }
    </style>`);
    if (mouse === "pointer") {
      // A drag moves the crosshair as far as itself, as on the page at its own size, and not twice as far.
      for (const way of ["movementX", "movementY"]) {
        const { get } = Object.getOwnPropertyDescriptor(MouseEvent.prototype, way);
        const scaled = { get() { return get.call(this) * canvas.width / canvas.clientWidth; } };
        Object.defineProperty(MouseEvent.prototype, way, scaled);
      }
    }
    $("#seed").value = tideSeed;
    if (window.BB) {
      // engine/app.js: a grid of fights, a button for each tier.
      const { reset } = BB.Case.prototype;
      $(`#grid [data-id="${id}"]`).click();
      $(`[data-tier="${tier}"]`).click();
      BB.Case.prototype.reset = function (...how) {
        state = () => ({
          outcome: this.result, t: this.t / BB.FPS, player_hp: this.body.hp,
          boss_hp: this.boss.hp, boss_max_hp: this.boss.max_hp,
        });
        return reset.apply(this, how);
      };
      // It stops the loop for a moment at every hit, for the look of it. The original's own runs have no such stop.
      BB.Juice.prototype.takeHitstop = () => 0;
    } else {
      // _native/shell.js and app3d.js: a list of each.
      const { tick } = NativeBench.Session.prototype;
      $("#case").value = id;
      $("#difficulty").value = String(GAME_MODULE.tiers[tier]);
      NativeBench.Session.prototype.tick = function (...how) {
        state = () => {
          const [player_hp, , boss_hp, boss_max_hp] = this.game.health();
          return { outcome: this.game.outcome, t: this.game.t / GAME_MODULE.hz, player_hp, boss_hp, boss_max_hp };
        };
        return tick.apply(this, how);
      };
    }
    $("#start").click();
    canvas.focus();
  });
})(FIGHT);
