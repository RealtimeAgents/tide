// bar.js question | yes | no: prints what OpenSkydive's command bar asks, once it is there, or presses "Agree"
// or "Decline". It goes through the accessibility interface: no mouse, and the application in front stays.
const windows = Application("System Events").processes.byName("OpenSkydive").windows;
const NAMES = { question: "consentNotice", yes: "consentAgree", no: "consentDecline" };

function identifier(element) {
  try {
    return element.attributes.byName("AXIdentifier").value();
  } catch (error) {
    return null; // it has none
  }
}

function run([what]) {
  for (let i = 0; i < 40; i++) {
    try {
      const elements = windows().flatMap((window) => window.entireContents());
      const found = elements.find((element) => identifier(element) === NAMES[what]);
      if (found) return what === "question" ? found.value() : void found.actions.byName("AXPress").perform();
    } catch (error) {
      // a window that changed meanwhile
    }
    delay(0.25);
  }
}
