---
name: NiceGUI's gzip middleware holds back a stream's small frames
description: NiceGUI wraps the app in Starlette's GZipMiddleware; a StreamingResponse of small chunks to a client that accepts gzip gets the gzip header, then nothing until the stream ends, because zlib keeps the compressed output until its buffer fills. An endless stream of small frames (meters, events) never arrives. Send `Content-Encoding: identity` (or text/event-stream).
type: project
---

**A route that streams small chunks through NiceGUI's app must say `Content-Encoding: identity`,
or the browser receives nothing until the stream ends.**

`ui.run` adds Starlette's `GZipMiddleware` to the app (`gzip_middleware_factory`, on by
default). For a streamed response to a client sending `Accept-Encoding: gzip` (every browser's
`fetch`), its responder writes each chunk into a `GzipFile` and sends whatever the buffer holds,
without flushing. zlib keeps the compressed output until it has about 16 KB, so small chunks
produce empty body messages: in a test of 50 four-byte chunks, the client got the gzip header,
48 empty messages, and all the data only in the last one, when the stream ended. A stream that
never ends never delivers.

The middleware passes a response through untouched when it already has a `Content-Encoding`
header, or when its media type is `text/event-stream` (Starlette's
`DEFAULT_EXCLUDED_CONTENT_TYPES`). So:

- Binary frames (`application/octet-stream`): add `Content-Encoding: identity`, as
  haybale-audio's meters route does (`haybale_audio/editors/meter_stream.py`).
- Server-sent events: `text/event-stream` is already excluded.
- Large chunks (MJPEG frames of tens of KB, haybale-image's viewer) fill zlib's buffer and get
  through, but late and compressed for nothing; the same header avoids both.

The symptom is silent: the route answers 200, the `fetch` resolves, and the reader waits forever
on its first `read()`. Test the route over the app with an `accept-encoding: gzip` request, not by
calling the generator.
