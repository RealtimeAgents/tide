// The page's speech. Chrome has no voices in the sandbox, so speechSynthesis would say nothing and never end; here
// each sentence is a sound that was made when the task was converted. SOUNDS, set before this, has the file of each.
(() => {
  let before = Promise.resolve();
  const say = (said) => new Promise((ended) => {
    const audio = new Audio(SOUNDS[said.text]), tell = (what) => said.dispatchEvent(new SpeechSynthesisEvent(what, { utterance: said }));
    audio.playbackRate = said.rate;
    audio.volume = said.volume;
    audio.onplaying = () => tell("start");
    audio.onended = () => { tell("end"); ended(); };
    audio.play();
  });
  speechSynthesis.speak = (said) => {
    if (!SOUNDS[said.text]) throw new Error("No sound was made for: " + said.text);
    before = before.then(() => say(said));
  };
})();
