/* Mia's voice and hearing. Speech is made and understood on our own server (app/speech.py);
   here we play it, and record the patient until they stop talking. */
const Voice = (() => {
  const Context = window.AudioContext || window.webkitAudioContext;
  const supported = Boolean(Context && window.MediaRecorder && navigator.mediaDevices?.getUserMedia);
  const sounds = new Map();  // recently heard sentences
  let server = false;        // does the server have the voice models?
  let context = null;
  let stream = null;         // the microphone
  let source = null;
  let ears = null;           // measures how loud the microphone is
  let silence = null;        // ends whatever is playing
  let generation = 0;        // anything started before the latest stop() is ignored

  async function check() {
    try { server = (await (await fetch("/api/voice")).json()).available; }
    catch { server = false; }
  }

  /** Browsers only start audio from a tap, so this is called from one. */
  function unlock() {
    if (!Context) return;
    context ||= new Context();
    if (context.state !== "running") context.resume().catch(() => {});
  }

  const micOn = () => Boolean(stream?.getAudioTracks().some((track) => track.readyState === "live"));

  /** Asks for the microphone, once. */
  async function enable() {
    unlock();
    if (micOn()) return;
    stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    ears = context.createAnalyser();
    ears.fftSize = 1024;
    source = context.createMediaStreamSource(stream);
    source.connect(ears);
    unlock();
  }

  function releaseMic() {
    stream?.getTracks().forEach((track) => track.stop());
    source?.disconnect();
    stream = source = null;
  }

  function stop() {
    generation += 1;
    silence?.();
  }

  function loudness(meter) {
    const samples = new Float32Array(meter.fftSize);
    meter.getFloatTimeDomainData(samples);
    return Math.sqrt(samples.reduce((sum, x) => sum + x * x, 0) / samples.length);
  }

  function sound(session, text) {
    if (!sounds.has(text)) {
      const request = fetch(`/api/session/${session}/speech`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
      }).then(async (response) => {
        if (!response.ok) throw new Error("no speech");
        return context.decodeAudioData(await response.arrayBuffer());
      });
      request.catch(() => sounds.delete(text));
      sounds.set(text, request);
      if (sounds.size > 30) sounds.delete(sounds.keys().next().value);
    }
    return sounds.get(text);
  }

  function play(buffer, level) {
    return new Promise((resolve) => {
      const player = context.createBufferSource();
      const meter = context.createAnalyser();
      meter.fftSize = 512;
      player.buffer = buffer;
      player.connect(meter);
      meter.connect(context.destination);
      const ticker = setInterval(() => level(Math.min(1, loudness(meter) * 6)), 60);
      let timer;
      const done = () => {
        clearInterval(ticker);
        clearTimeout(timer);
        silence = null;
        player.onended = null;
        try { player.stop(); } catch { /* it had not started */ }
        player.disconnect();
        resolve();
      };
      timer = setTimeout(done, buffer.duration * 1000 + 1500);  // if the browser never reports the end
      player.onended = done;
      silence = done;
      player.start();
    });
  }

  /** Says `text`. Resolves to false if something else took over meanwhile. */
  async function say(session, text, level = () => {}) {
    stop();
    const mine = generation;
    const lines = (text.match(/[^.?!]+[.?!]*/g) || []).map((line) => line.trim()).filter(Boolean);
    // Fetched in order, each as soon as the one before has arrived, to avoid gaps.
    let previous = Promise.resolve();
    const queue = lines.map((line) => (previous = previous.then(() => sound(session, line))));
    queue.forEach((item) => item.catch(() => {}));
    for (const item of queue) {
      let buffer;
      try { buffer = await item; }
      catch (error) {
        if (mine !== generation) return false;
        throw error;
      }
      if (mine !== generation) return false;
      await play(buffer, level);
      if (mine !== generation) return false;
    }
    return true;
  }

  /** Records one reply: from now until the patient has spoken and then paused. */
  function record(events) {
    const mine = generation;
    return new Promise((resolve, reject) => {
      if (!micOn()) return reject(new Error("no microphone"));
      let recorder;
      let startedAt;
      let spokeAt = 0;
      let lastLoud = 0;
      let loud = 0;
      let floor = 0.01;  // the room's own noise, followed as it changes
      const begin = () => {
        const parts = [];
        recorder = new MediaRecorder(stream);
        recorder.parts = parts;
        recorder.ondataavailable = (event) => { if (event.data.size) parts.push(event.data); };
        recorder.start();
        startedAt = performance.now();
      };
      try { begin(); } catch (error) { return reject(error); }

      const end = (keep) => {
        clearInterval(ticker);
        const last = recorder;
        last.onstop = () => resolve(keep ? new Blob(last.parts, { type: last.mimeType }) : null);
        if (last.state === "inactive") resolve(null);
        else last.stop();
      };
      const ticker = setInterval(() => {
        if (mine !== generation) return end(false);
        const now = performance.now();
        const level = loudness(ears);
        loud = level > Math.max(0.018, floor * 3) ? loud + 1 : 0;
        floor += (level - floor) * (level < floor ? 0.2 : spokeAt ? 0.002 : 0.01);
        events.level(Math.min(1, level * 8));
        if (loud) lastLoud = now;
        if (!spokeAt && loud >= 3) {
          spokeAt = now;
          events.speech();
        }
        if (spokeAt) {
          // a short reply ends after a short pause, a long one is given more time
          if (now - lastLoud > (now - spokeAt < 2500 ? 800 : 1200) || now - spokeAt > 25000) end(true);
        } else if (now - startedAt > 9000) {
          recorder.ondataavailable = null;  // nothing was said: throw the silence away
          recorder.stop();
          try { begin(); } catch (error) { clearInterval(ticker); return reject(error); }
          events.quiet();
        }
      }, 50);
    });
  }

  /** The patient's next reply as text; null if something else took over. */
  async function listen(session, events) {
    stop();
    const mine = generation;
    const recording = await record(events);
    if (!recording || mine !== generation) return null;
    events.thinking();
    const response = await fetch(`/api/session/${session}/listen`, {
      method: "POST",
      headers: { "Content-Type": recording.type || "application/octet-stream" },
      body: recording,
    });
    if (!response.ok) throw new Error("not understood");
    const { text } = await response.json();
    return mine === generation ? text : null;
  }

  return {
    check,
    unlock,
    enable,
    micOn,
    say,
    listen,
    stop,
    releaseMic,
    release: () => { stop(); releaseMic(); },
    available: () => supported && server,
    ready: () => server && context?.state === "running",
  };
})();
