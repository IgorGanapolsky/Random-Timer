// Browser demo of the random timer. Nothing is sent or stored.
(() => {
  const form = document.getElementById("demo");
  const min = document.getElementById("min");
  const max = document.getElementById("max");
  const go = document.getElementById("go");
  const status = document.getElementById("status");
  let pending = null;
  let audio = null;

  function beep() {
    if (!audio) return;
    for (let i = 0; i < 4; i += 1) {
      const tone = audio.createOscillator();
      const gain = audio.createGain();
      tone.type = "square";
      tone.frequency.value = 880;
      gain.gain.value = 0.2;
      tone.connect(gain).connect(audio.destination);
      tone.start(audio.currentTime + i * 0.3);
      tone.stop(audio.currentTime + i * 0.3 + 0.18);
    }
  }

  function finish(text) {
    clearTimeout(pending);
    pending = null;
    go.textContent = "Start";
    min.disabled = max.disabled = false;
    status.textContent = text;
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (pending !== null) {
      finish("Stopped.");
      return;
    }
    const low = Number(min.value);
    const high = Number(max.value);
    if (high < low) {
      status.textContent = "The longest time must be at least the shortest.";
      return;
    }
    // Browsers only allow sound that starts from a tap, so open it here.
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (AudioCtx) {
      audio = audio || new AudioCtx();
      audio.resume();
    }
    min.disabled = max.disabled = true;
    go.textContent = "Stop";
    status.textContent = "Running. You don't know when it will go off.";
    pending = setTimeout(() => {
      beep();
      finish("Go!");
    }, (low + Math.random() * (high - low)) * 1000);
  });
})();
