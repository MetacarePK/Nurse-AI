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
  let sounding = false;      // is her voice coming out of the speaker right now?
  let quietSince = 0;        // when it last stopped

  async function check() {
    try { server = (await (await fetch(`/api/voice?lang=${LANG}`)).json()).available; }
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

  // Before there is a visit (name and date of birth) there is no session to speak or listen for.
  // (A visit knows its language; before there is one, the page says which.)
  const route = (session, end) => (session ? `/api/session/${session}/${end}` : `/api/intake/${end}?lang=${LANG}`);

  function sound(session, text) {
    if (!sounds.has(text)) {
      const request = fetch(route(session, "speech"), {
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

  /** Split the same way as the server (app/speech.py). Each choice ends in ";", so it is its own line. */
  const split = (text) => (text.match(/[^.?!;]+[.?!;]*/g) || []).map((line) => line.trim()).filter(Boolean);

  /** The silence after a line, in ms. Longer after a choice, so each one can be taken in. */
  const breath = (line) => (line.endsWith(";") ? 700 : 250);

  /** The lines, fetched in order, each as soon as the one before has arrived. */
  function queue(session, lines) {
    let previous = Promise.resolve();
    const items = lines.map((line) => (previous = previous.then(() => sound(session, line))));
    items.forEach((item) => item.catch(() => {}));
    return items;
  }

  /** Starts fetching what Mia is about to say, so it is ready the moment she can say it. */
  function prefetch(session, text) {
    window.Avatar?.fetch(text);
    if (context) queue(session, split(text));
  }

  let delay = null;
  function delayed() {
    if (!delay) {
      delay = context.createDelay();
      delay.delayTime.value = 0.04;  // lips a touch ahead of the voice looks natural, behind it does not
      delay.connect(context.destination);
    }
    return delay;
  }

  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  /** Plays one line, with the nurse's lips if there is a clip for it. */
  async function play(buffer, line, level, cancelled) {
    // Her clip is given a moment to load; after that the line is heard without it.
    if (window.Avatar) await Promise.race([window.Avatar.prepare(line), sleep(900)]);
    if (cancelled()) return;
    // Her voice waits until the picture is really moving, so her lips are not behind it.
    const lips = await window.Avatar?.play(line);
    if (cancelled()) { window.Avatar?.hush(); return; }
    await new Promise((resolve) => {
      const player = context.createBufferSource();
      const meter = context.createAnalyser();
      meter.fftSize = 512;
      player.buffer = buffer;
      player.connect(meter);
      meter.connect(lips ? delayed() : context.destination);
      const ticker = setInterval(() => level(Math.min(1, loudness(meter) * 6)), 60);
      let timer;
      const done = () => {
        clearInterval(ticker);
        clearTimeout(timer);
        silence = null;
        sounding = false;
        quietSince = performance.now();
        player.onended = null;
        try { player.stop(); } catch { /* it had not started */ }
        player.disconnect();
        window.Avatar?.hush();
        resolve();
      };
      timer = setTimeout(done, buffer.duration * 1000 + 1500);  // if the browser never reports the end
      player.onended = done;
      silence = done;
      sounding = true;
      player.start();
    });
  }

  /** Says the lines one after another, until `cancelled`. `at` is told which one is playing. */
  async function sayLines(session, lines, level, cancelled, at = () => {}) {
    for (const [i, item] of queue(session, lines).entries()) {
      let buffer;
      try { buffer = await item; }
      catch (error) {
        if (cancelled()) return;
        throw error;
      }
      if (cancelled()) return;
      at(i);
      await play(buffer, lines[i], level, cancelled);
      if (cancelled()) return;
      if (i < lines.length - 1) {
        await sleep(breath(lines[i]));
        if (cancelled()) return;
      }
    }
  }

  /** Says `text`. Resolves to false if something else took over meanwhile. */
  async function say(session, text, level = () => {}) {
    stop();
    const mine = generation;
    window.Avatar?.fetch(text);
    await sayLines(session, split(text), level, () => mine !== generation);
    return mine === generation;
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
    const response = await fetch(route(session, "listen"), {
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
        const talking = !speaking && Boolean(events.talking?.());  // Mia is speaking, the patient is not yet
        if ((talking && !events.barge) || (!speaking && events.ignore?.())) {
          before = [];
          loud = 0;
          waitingSince = now;
          return;
        }
        // The extra care is only needed while her voice can be heard, not between her sentences.
        const overVoice = talking && (sounding || now - quietSince < 250);
        let sum = 0;
        for (let i = 0; i < block.length; i++) sum += block[i] * block[i];
        const level = Math.sqrt(sum / block.length);
        // Over her own voice it takes a louder, longer sound, so she does not hear herself.
        const above = level > Math.max(overVoice ? 0.03 : 0.018, floor * 3);
        // over her voice, a gap between syllables does not start the count again
        loud = above ? loud + 1 : overVoice ? Math.max(0, loud - 1) : 0;
        floor += (level - floor) * (level < floor ? 0.2 : speaking ? 0.002 : overVoice ? 0.02 : 0.01);
        if (!talking) events.level(Math.min(1, level * 8));
        if (above) lastLoud = now;

        if (!speaking) {
          before.push(block);
          // a longer run-up over her voice, where it takes longer to be sure the patient is speaking
          while (before.length > 1 && (before.length * block.length) / rate > (overVoice ? 0.6 : 0.5)) before.shift();
          if (talking) waitingSince = now;
          if (loud >= (overVoice ? 4 : 3)) {
            speaking = true;
            spokeAt = now;
            heard = before;
            before = [];
            events.speech(overVoice);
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

  // accents dropped, so Spanish words are compared whole
  const wordsOf = (text) => text.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "").match(/[a-z0-9']+/g) || [];
  /** Nothing but words from the line she was saying: most likely her own voice from the speaker. */
  const isEcho = (heard, line) => {
    const said = wordsOf(line);
    const got = wordsOf(heard);
    return got.length > 0 && got.every((word) => said.includes(word));
  };

  /**
   * Says `text` (which may be empty) while already listening, so the patient can answer over her.
   * Resolves to their words ("" if it was only noise), or null if something else took over.
   * Words spoken over her that are also in her line may be her own voice. They are dropped, unless
   * `events.answers(words)` says they are one of the answers: then `events.unsure()` is called first,
   * so that the page asks before recording them.
   */
  async function converse(session, text, events) {
    stop();
    const mine = generation;
    window.Avatar?.fetch(text);
    let lines = split(text);
    for (let interruptions = 0; ;) {
      let talking = lines.length > 0;
      let at = 0;
      let cut = -1;  // the line the patient spoke over
      let over = false;  // ...and whether her voice was sounding at the time
      const cancelled = () => cut >= 0 || mine !== generation;
      const reply = record(session, {
        ...events,
        barge: events.barge && interruptions < 2,  // twice mistaken: let her finish
        talking: () => talking,
        speech: (overVoice) => {
          if (talking) { cut = at; over = overVoice; talking = false; silence?.(); }
          events.speech();
        },
      });
      reply.catch(() => {});  // reported below
      if (talking) events.speaking();
      try {
        await sayLines(session, lines, events.level, cancelled, (i) => { at = i; });
      } catch {
        // The question is on screen, so carry on and listen.
      }
      talking = false;
      if (!cancelled()) {
        if (events.ignore?.()) abandon?.();  // answering by hand: nothing to listen for
        else events.listening();
      }
      const words = await reply;
      if (mine !== generation) return null;
      if (cut < 0 || (words && (!over || !isEcho(words, lines[cut])))) return words;
      if (words && events.answers?.(words)) {
        events.unsure();
        return words;
      }
      // A cough, or her own voice: she carries on from the line that was cut off.
      interruptions += 1;
      lines = lines.slice(cut);
    }
  }

  return {
    check,
    unlock,
    enable,
    micOn,
    say,
    converse,
    prefetch,
    stop,
    releaseMic,
    release: () => { stop(); releaseMic(); },
    available: () => supported && server,
  };
})();
