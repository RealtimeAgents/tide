// Prints what Blood Fall asks at the pointer, such as "Run shell script. Run destructive script?" It draws
// these words and gives them to nobody else, so they are read off the screen, with macOS's own reader of text.
ObjC.import("AppKit");
ObjC.import("Vision");
const here = Application.currentApplication();
here.includeStandardAdditions = true;

// The lines on the screen, with their places in shares of it, from the bottom left.
function read() {
  const picture = "/tmp/blood-fall-asks.png";
  here.doShellScript(`screencapture -x ${picture}`);
  const handler = $.VNImageRequestHandler.alloc.initWithURLOptions($.NSURL.fileURLWithPath(picture), $());
  const request = $.VNRecognizeTextRequest.alloc.init;
  request.recognitionLevel = 0; // the accurate one, as the letters are small
  if (!handler.performRequestsError($([request]), null)) return [];
  const found = request.results;
  return Array.from({ length: found.count }, (_, i) => found.objectAtIndex(i)).map((line) => {
    const { origin, size } = line.boundingBox;
    const text = ObjC.unwrap(line.topCandidates(1).firstObject.string);
    return { text, left: origin.x, bottom: origin.y, height: size.height };
  });
}

function run() {
  const lines = read();
  // Below its words stands "Tab to approve · Esc to cancel".
  const last = lines.find(({ text }) => /to approve.*cancel/i.test(text));
  if (!last) return "";
  const above = lines.filter(
    ({ left, bottom }) => Math.abs(left - last.left) < 0.01 && bottom > last.bottom && bottom - last.bottom < 0.12,
  );
  return above.sort((a, b) => b.bottom - a.bottom).map(({ text }) => text).join(". ");
}
