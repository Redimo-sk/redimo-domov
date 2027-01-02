// Beží vo vlákne zvuku. Vzorky z mikrofónu odovzdáva stránke po dvadsatinách sekundy, nič iné s nimi nerobí a na výstup nedáva nič.
registerProcessor("mikrofonzvuk", class extends AudioWorkletProcessor {
  constructor() {
    super();
    this.kus = new Float32Array(Math.ceil(sampleRate / 20 / 128) * 128);
    this.n = 0;
  }
  process([vstup]) {
    if (!vstup.length) return true;
    this.kus.set(vstup[0], this.n);
    this.n += vstup[0].length;
    if (this.n === this.kus.length) { this.port.postMessage(this.kus); this.n = 0; }
    return true;
  }
});
