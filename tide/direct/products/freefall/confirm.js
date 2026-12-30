// Has the user confirm what Freefall asks in the pill at its pointer, as it comes. Only a person can say yes
// there, not Freefall's own clicks and keys, and this takes the way it has for one who does not see the screen:
// the actions "Do it now" and "Cancel" of the accessibility interface. The application in front stays.
ObjC.import("AppKit");
ObjC.import("ApplicationServices");
for (const [name, type] of Object.entries({
  AXUIElementCreateApplication: ["id", ["int"]],
  AXUIElementCopyAttributeValue: ["int", ["id", "id", "id *"]],
  AXUIElementCopyActionNames: ["int", ["id", "id *"]],
  AXUIElementPerformAction: ["int", ["id", "id"]],
})) ObjC.bindFunction(name, type);
const here = Application.currentApplication();
here.includeStandardAdditions = true;

function get(element, name) {
  const value = Ref();
  return $.AXUIElementCopyAttributeValue(element, $(name), value) === 0 ? value[0] : null;
}
const list = (found) => (found ? Array.from({ length: found.count }, (_, i) => found.objectAtIndex(i)) : []);
const within = (element) => list(get(element, "AXChildren")).flatMap((child) => [child, ...within(child)]);
const said = (element) => String(ObjC.unwrap(get(element, "AXDescription") || $("")) || "");

function pill() {
  const running = $.NSRunningApplication.runningApplicationsWithBundleIdentifier("ai.freefall.app").firstObject;
  if (running.isNil()) return undefined;
  const windows = list(get($.AXUIElementCreateApplication(running.processIdentifier), "AXWindows"));
  return windows.flatMap(within).find((element) => said(element).startsWith("Freefall wants to "));
}

function act(element, name) {
  const names = Ref();
  $.AXUIElementCopyActionNames(element, names);
  const action = list(names[0]).find((one) => ObjC.unwrap(one).startsWith("Name:" + name));
  if (!action) throw new Error("Freefall's pill has no " + name);
  $.AXUIElementPerformAction(element, action);
}

for (;;) {
  delay(0.25);
  const asks = pill();
  if (!asks) continue;
  const question = said(asks).replace(/ in \d+ seconds$/, "");
  const quoted = "'" + question.replace(/'/g, "'\\''") + "'";
  const yes = here.doShellScript(`"$TIDE_USER" asks ${quoted}`) === "yes";
  console.log(`${question}: ${yes ? "yes" : "no"}`);
  // It takes no yes in the first second of its question.
  for (let shown, i = 0; i < 20 && (shown = pill()); i++) {
    act(shown, yes ? "Do it now" : "Cancel");
    delay(0.25);
  }
}
