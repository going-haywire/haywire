/**
 * Level meter: one side's channels as horizontal bars on a canvas, drawn from the editor's
 * meters route (haybale_audio/editors/meter_stream.py).
 *
 * Every meter of a page that reads one endpoint shares one fetch() of it: the first one mounted
 * opens it, the last one unmounted aborts it, so the route streams only while a fold-out is open.
 * An unmount followed by a mount within ABORT_DELAY_MS (a row redrawn) keeps the fetch.
 *
 * A frame is [length: u16 LE][entries], each entry [slot: u8][channels: u8][a byte per channel]:
 * 0 below -60 dBFS, up to 254 at full scale, 255 clipping. The canvas rises at once, falls at
 * FALL_PER_S, holds each channel's peak for HOLD_MS and marks a clip for CLIP_MS. It draws on
 * animation frames only while something moves.
 */

const FULL = 254
const CLIP = 255
const FALL_PER_S = 1.2 // of the bar's width a second: about 24 dB/s on the 60 dB scale
const HOLD_MS = 1500
const CLIP_MS = 2000
const ABORT_DELAY_MS = 1000
const RECONNECT_MS = 1000
const BAR_PX = 6
const GAP_PX = 2
const CLIP_PX = 4
// The dB marks drawn under the bars: -40, -20, -6 on the -60..0 scale.
const MARKS = [-40, -20, -6].map((db) => (db + 60) / 60)

/** endpoint -> { subscribers: Map<slot, Set<callback>>, abort, closeTimer } */
const streams = new Map()

function subscribe(endpoint, slot, callback) {
  let stream = streams.get(endpoint)
  if (!stream) {
    stream = { subscribers: new Map(), abort: null, closeTimer: null }
    streams.set(endpoint, stream)
  }
  if (stream.closeTimer) {
    clearTimeout(stream.closeTimer)
    stream.closeTimer = null
  }
  if (!stream.subscribers.has(slot)) stream.subscribers.set(slot, new Set())
  stream.subscribers.get(slot).add(callback)
  if (!stream.abort) read(endpoint, stream)
  return () => {
    const callbacks = stream.subscribers.get(slot)
    if (callbacks) {
      callbacks.delete(callback)
      if (!callbacks.size) stream.subscribers.delete(slot)
    }
    if (!stream.subscribers.size && !stream.closeTimer) {
      stream.closeTimer = setTimeout(() => {
        stream.closeTimer = null
        if (stream.subscribers.size) return
        if (stream.abort) stream.abort.abort()
        stream.abort = null
        streams.delete(endpoint)
      }, ABORT_DELAY_MS)
    }
  }
}

async function read(endpoint, stream) {
  const abort = new AbortController()
  stream.abort = abort
  while (stream.abort === abort) {
    try {
      const response = await fetch(endpoint, { signal: abort.signal, cache: 'no-store' })
      if (!response.ok || !response.body) throw new Error(`meters: ${response.status}`)
      const reader = response.body.getReader()
      let pending = new Uint8Array(0)
      for (;;) {
        const { value, done } = await reader.read()
        if (done) break
        pending = concat(pending, value)
        pending = deliver(stream, pending)
      }
    } catch (error) {
      if (abort.signal.aborted) return
    }
    if (stream.abort !== abort) return
    // The stream ended or failed: the meters fall, rather than hold their last level.
    stream.subscribers.forEach((callbacks) => callbacks.forEach((callback) => callback(null)))
    await new Promise((resolve) => setTimeout(resolve, RECONNECT_MS))
  }
}

function concat(a, b) {
  if (!a.length) return b
  const out = new Uint8Array(a.length + b.length)
  out.set(a, 0)
  out.set(b, a.length)
  return out
}

/** Hand each whole frame in `bytes` to its slots' subscribers; return what is left of a frame. */
function deliver(stream, bytes) {
  let at = 0
  while (bytes.length - at >= 2) {
    const length = bytes[at] | (bytes[at + 1] << 8)
    if (bytes.length - at - 2 < length) break
    const end = at + 2 + length
    const seen = new Set()
    let i = at + 2
    while (i + 2 <= end) {
      const slot = bytes[i]
      const channels = bytes[i + 1]
      const levels = bytes.subarray(i + 2, Math.min(end, i + 2 + channels))
      i += 2 + channels
      seen.add(slot)
      const callbacks = stream.subscribers.get(slot)
      if (callbacks) callbacks.forEach((callback) => callback(levels))
    }
    // A slot without an entry neither plays nor records: its meters fall.
    stream.subscribers.forEach((callbacks, slot) => {
      if (!seen.has(slot)) callbacks.forEach((callback) => callback(null))
    })
    at = end
  }
  return at ? bytes.slice(at) : bytes
}

export default {
  template: `<canvas ref="canvas" class="hw-level-meter" style="display: block; width: 100%"></canvas>`,

  props: {
    endpoint: { type: String, required: true },
    slot: { type: Number, required: true },
    channels: { type: Number, default: 1 }
  },

  mounted() {
    this.levels = new Float32Array(this.channels) // shown, 0..1
    this.peaks = new Float32Array(this.channels)
    this.peakAt = new Float64Array(this.channels)
    this.clipAt = new Float64Array(this.channels)
    this.last = performance.now()
    this.frame = null
    this.readColours()
    this.themeObserver = new MutationObserver(() => {
      this.readColours()
      this.schedule()
    })
    for (const el of [document.documentElement, document.body]) {
      this.themeObserver.observe(el, { attributes: true, attributeFilter: ['class', 'data-theme'] })
    }
    this.resize()
    this.unsubscribe = subscribe(this.endpoint, this.slot, (levels) => this.take(levels))
    this.schedule()
  },

  unmounted() {
    if (this.unsubscribe) this.unsubscribe()
    if (this.themeObserver) this.themeObserver.disconnect()
    if (this.frame) cancelAnimationFrame(this.frame)
    this.frame = null
  },

  methods: {
    readColours() {
      const style = getComputedStyle(this.$refs.canvas)
      const token = (name, fallback) => style.getPropertyValue(name).trim() || fallback
      this.colours = {
        track: token('--hw-border', '#8884'),
        ok: token('--hw-success', '#4caf50'),
        warn: token('--hw-warning', '#ff9800'),
        clip: token('--hw-danger', '#f44336'),
        mark: token('--hw-text-muted', '#888')
      }
    },

    resize() {
      const canvas = this.$refs.canvas
      const rows = this.levels.length
      const height = rows * BAR_PX + (rows - 1) * GAP_PX
      canvas.style.height = `${height}px`
      const ratio = window.devicePixelRatio || 1
      const width = canvas.clientWidth || 200
      canvas.width = Math.round(width * ratio)
      canvas.height = Math.round(height * ratio)
    },

    take(levels) {
      const now = performance.now()
      if (levels && levels.length !== this.levels.length) {
        this.levels = new Float32Array(levels.length)
        this.peaks = new Float32Array(levels.length)
        this.peakAt = new Float64Array(levels.length)
        this.clipAt = new Float64Array(levels.length)
        this.resize()
      }
      for (let c = 0; c < this.levels.length; c++) {
        const byte = levels ? levels[c] : 0
        if (byte === CLIP) this.clipAt[c] = now
        const level = Math.min(byte, FULL) / FULL
        if (level >= this.levels[c]) this.levels[c] = level // rises at once
        if (level >= this.peaks[c]) {
          this.peaks[c] = level
          this.peakAt[c] = now
        }
      }
      this.target = levels
      this.schedule()
    },

    schedule() {
      if (!this.frame) this.frame = requestAnimationFrame((t) => this.draw(t))
    },

    draw(now) {
      this.frame = null
      const canvas = this.$refs.canvas
      if (!canvas) return
      if (canvas.width !== Math.round((canvas.clientWidth || 200) * (window.devicePixelRatio || 1))) this.resize()
      const dt = Math.max(0, (now - this.last) / 1000)
      this.last = now
      const ctx = canvas.getContext('2d')
      const ratio = window.devicePixelRatio || 1
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0)
      const width = canvas.width / ratio
      const meterWidth = width - CLIP_PX - GAP_PX
      ctx.clearRect(0, 0, width, canvas.height / ratio)
      let moving = false
      for (let c = 0; c < this.levels.length; c++) {
        const target = this.target ? Math.min(this.target[c] ?? 0, FULL) / FULL : 0
        // Falls slowly towards the latest level; take() raised it at once.
        this.levels[c] = Math.max(target, this.levels[c] - FALL_PER_S * dt)
        if (now - this.peakAt[c] > HOLD_MS) {
          this.peaks[c] = Math.max(this.levels[c], this.peaks[c] - FALL_PER_S * dt)
        }
        const clipped = now - this.clipAt[c] < CLIP_MS
        if (this.levels[c] > 0 || this.peaks[c] > 0 || clipped) moving = true
        const y = c * (BAR_PX + GAP_PX)
        ctx.fillStyle = this.colours.track
        ctx.fillRect(0, y, meterWidth, BAR_PX)
        const level = this.levels[c]
        ctx.fillStyle = level > (60 - 6) / 60 ? this.colours.warn : this.colours.ok
        ctx.fillRect(0, y, meterWidth * level, BAR_PX)
        if (this.peaks[c] > 0) {
          ctx.fillStyle = this.peaks[c] > (60 - 6) / 60 ? this.colours.warn : this.colours.ok
          ctx.fillRect(Math.max(0, meterWidth * this.peaks[c] - 2), y, 2, BAR_PX)
        }
        ctx.fillStyle = this.colours.mark
        for (const mark of MARKS) ctx.fillRect(Math.round(meterWidth * mark), y + BAR_PX - 2, 1, 2)
        ctx.fillStyle = clipped ? this.colours.clip : this.colours.track
        ctx.fillRect(width - CLIP_PX, y, CLIP_PX, BAR_PX)
      }
      if (moving) this.schedule()
    }
  }
}
