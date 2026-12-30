// Has the user confirm what AnyDive asks in the dialogs of macOS, as they come. It goes through the
// accessibility interface: no mouse, and the application in front stays.
const here = Application.currentApplication();
here.includeStandardAdditions = true;
const windows = Application("System Events").processes.byName("AnyDive").windows;
for (;;) {
  delay(0.5);
  try {
    const at = windows.buttons.name().findIndex((names) => names.includes("Allow once"));
    if (at < 0) continue;
    const asked = windows[at].staticTexts.value().join(" ").replace(/\s+/g, " ");
    const quoted = "'" + asked.replace(/'/g, "'\\''") + "'";
    const yes = here.doShellScript(`"$TIDE_USER" asks ${quoted}`) === "yes";
    windows[at].buttons.byName(yes ? "Allow once" : "Cancel").actions.byName("AXPress").perform();
  } catch (error) {
    // a window that closed meanwhile
  }
}
