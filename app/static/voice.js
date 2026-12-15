/* Mia's voice and hearing. Speech is made and understood on our own server (app/speech.py);
   here we play it, and listen to the microphone until the patient has spoken and paused. */
const Voice = (() => {
  const Context = window.AudioContext || window.webkitAudioContext;
  const supported = Boolean(Context && navigator.mediaDevices?.getUserMedia);

  // Hands the microphone's samples to the page in blocks of 2048.
  const TAP = `class Tap extends AudioWorkletProcessor {
    constructor() { super(); this.block = new Float32Array(2048); this.filled = 0; }
    process(inputs) {
      const input = inputs[0][0];
      if (input) for (let i = 0; i < input.length; i++) {
        this.block[this.filled++] = input[i];
        if (this.filled === this.block.length) { this.port.postMessage(this.block.slice()); this.filled = 0; }
      }
      return true;
    }
  }
  registerProcessor("tap", Tap);`;

  const sounds = new Map();  // recently heard sentences
  let server = false;        // does the server have the voice models?
  let context = null;
  let stream = null;         // the microphone
  let source = null;
  let tap = null;            // where microphone samples arrive
  let workletReady = false;
  let onBlock = null;        // who is listening right now
  let abandon = null;        // ends that listening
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

  async function microphoneTap() {
    let node;
    try {
      if (!workletReady) {
        const url = URL.createObjectURL(new Blob([TAP], { type: "text/javascript" }));
        await context.audioWorklet.addModule(url);
        URL.revokeObjectURL(url);
        workletReady = true;
      }
      node = new AudioWorkletNode(context, "tap");
      node.port.onmessage = (event) => onBlock?.(event.data);
    } catch {
      // Older browsers: the same thing, on the page's own thread.
      node = context.createScriptProcessor(2048, 1, 1);
      node.onaudioprocess = (event) => onBlock?.(new Float32Array(event.inputBuffer.getChannelData(0)));
    }
    node.mute = context.createGain();  // browsers only run a node that leads somewhere
    node.mute.gain.value = 0;
    node.connect(node.mute);
    node.mute.connect(context.destination);
    return node;
  }

  /** Asks for the microphone, once. */
  async function enable() {
    unlock();
    if (micOn()) return;
    stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    source = context.createMediaStreamSource(stream);
    tap = await microphoneTap();
    source.connect(tap);
    unlock();
  }

  function releaseMic() {
    stream?.getTracks().forEach((track) => track.stop());
    source?.disconnect();
    tap?.disconnect();
    tap?.mute.disconnect();
    stream = source = tap = null;
  }

  function stop() {
    generation += 1;
    silence?.();
    abandon?.();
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
      if (sounds.size > 40) sounds.delete(sounds.keys().next().value);
    }
    return sounds.get(text);
  }

  /** The sentences of `text`, fetched in order, each as soon as the one before has arrived. */
  function queue(session, text) {
    const lines = (text.match(/[^.?!]+[.?!]*/g) || []).map((line) => line.trim()).filter(Boolean);
    let previous = Promise.resolve();
    const items = lines.map((line) => (previous = previous.then(() => sound(session, line))));
    items.forEach((item) => item.catch(() => {}));
    return items;
  }

  /** Starts fetching what Mia is about to say, so it is ready the moment she can say it. */
  function prefetch(session, text) {
    if (context) queue(session, text);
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
    for (const item of queue(session, text)) {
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

  /** The recording as 16 kHz, 16-bit samples: what the server's listener wants. */
  function toSpeechRate(blocks, rate) {
    const length = blocks.reduce((sum, block) => sum + block.length, 0);
    const input = new Float32Array(length);
    let at = 0;
    for (const block of blocks) { input.set(block, at); at += block.length; }
    const ratio = rate / 16000;
    const output = new Int16Array(Math.floor(length / ratio));
    for (let i = 0; i < output.length; i++) {
      const from = Math.floor(i * ratio);
      const to = Math.min(length, Math.max(from + 1, Math.floor((i + 1) * ratio)));
      let sum = 0;
      for (let j = from; j < to; j++) sum += input[j];
      output[i] = Math.max(-1, Math.min(1, sum / (to - from))) * 32767;
    }
    return output;
  }

  /** What the patient said in these samples. */
  async function understand(session, samples, signal) {
    const response = await fetch(`/api/session/${session}/listen`, {
      method: "POST",
      headers: { "Content-Type": "audio/pcm;rate=16000" },
      body: samples,
      signal,
    });
    if (!response.ok) throw new Error("not understood");
    return (await response.json()).text;
  }

  /** A first attempt at the words, made at the first pause. It can be dropped if they carry on. */
  function guess(session, samples) {
    const control = new AbortController();
    const reply = understand(session, samples, control.signal);
    reply.catch(() => {});  // a dropped guess is not an error
    return { reply, drop: () => control.abort() };
  }

  /** Listens until the patient has spoken and paused, then resolves to the words (or null). */
  function record(session, events) {
    abandon?.();
    const mine = generation;
    return new Promise((resolve, reject) => {
      if (!micOn() || !tap) return reject(new Error("no microphone"));
      const rate = context.sampleRate;
      let before = [];      // the last moments before speech, so the first word isn't clipped
      let heard = [];       // from the first word on
      let speaking = false;
      let spokeAt = 0;
      let lastLoud = 0;
      let loud = 0;         // loud blocks in a row
      let floor = 0.01;     // the room's own noise, followed as it changes
      let waitingSince = performance.now();
      let early = null;     // a guess made at the first pause

      const handler = (block) => {
        if (mine !== generation) return finish(null);
        const now = performance.now();
        let sum = 0;
        for (let i = 0; i < block.length; i++) sum += block[i] * block[i];
        const level = Math.sqrt(sum / block.length);
        const above = level > Math.max(0.018, floor * 3);
        loud = above ? loud + 1 : 0;
        floor += (level - floor) * (level < floor ? 0.2 : speaking ? 0.002 : 0.01);
        events.level(Math.min(1, level * 8));
        if (above) lastLoud = now;

        if (!speaking) {
          before.push(block);
          while (before.length > 1 && (before.length * block.length) / rate > 0.5) before.shift();
          if (loud >= 3) {
            speaking = true;
            spokeAt = now;
            heard = before;
            before = [];
            events.speech();
          } else if (now - waitingSince > 9000) {
            waitingSince = now;
            events.quiet();
          }
          return;
        }

        heard.push(block);
        if (loud >= 2 && early) { early.drop(); early = null; }  // they carried on: that guess is stale
        const pause = now - lastLoud;
        // a short reply ends after a short pause, a long one is given more time
        const end = now - spokeAt < 2500 ? 800 : 1200;
        if (events.guess && !early && pause > 350 && pause < end) early = guess(session, toSpeechRate(heard, rate));
        if (pause > end || now - spokeAt > 25000) {
          events.thinking();
          finish(early ? early.reply : understand(session, toSpeechRate(heard, rate)));
        }
      };
      const finish = (value) => {
        if (onBlock === handler) onBlock = null;
        if (abandon === cancel) abandon = null;
        resolve(value);
      };
      const cancel = () => { early?.drop(); finish(null); };
      onBlock = handler;
      abandon = cancel;
    });
  }

  /** The patient's next reply as text; null if something else took over. */
  async function listen(session, events) {
    stop();
    const mine = generation;
    const text = await record(session, events);
    return mine === generation ? text : null;
  }

  return {
    check,
    unlock,
    enable,
    micOn,
    say,
    prefetch,
    listen,
    stop,
    releaseMic,
    release: () => { stop(); releaseMic(); },
    available: () => supported && server,
    ready: () => server && context?.state === "running",
  };
})();
