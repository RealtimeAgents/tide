// speech.js FILE DEVICE: play a sound to one sound device, whichever the system uses otherwise.
// Prints how many seconds ago it began, once it is over, and how many it is long: the player says
// that it is over up to a quarter of a second late.
ObjC.import("AVFoundation");

function run([file, device]) {
  const failed = Ref();
  const player = $.AVAudioPlayer.alloc.initWithContentsOfURLError($.NSURL.fileURLWithPath(file), failed);
  if (player.isNil()) throw new Error(failed[0].localizedDescription.js);
  player.currentDevice = $(device);
  const began = Date.now();
  if (!player.play) throw new Error(`${device} plays nothing`);
  while (player.playing) delay(0.01);
  const seconds = (Date.now() - began) / 1000;
  // A machine that is too busy plays it with gaps, in which nobody would know the words.
  if (seconds > player.duration + 2) throw new Error(`it took ${seconds} s for ${player.duration}`);
  return `${seconds} ${player.duration}`;
}
