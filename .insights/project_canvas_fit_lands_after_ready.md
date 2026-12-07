---
name: The canvas fit lands after goto_ready
description: A canvas centres itself through a server round trip that can land after goto_ready and after the transform has held still for two frames, so geometry read then is pre-fit. Every canvas stamps data-hw-fit-done; wait_for_canvas_settled waits for it.
type: project
---

# The canvas fit lands after `goto_ready`

When a canvas mounts, the client reports it ready, the server answers with
`ZoomPan.center_on_content`, and `fitToContent` fits two frames after it is called. On a
slow server that whole round trip can land after `nav.goto_ready` has returned, and after
the pan/zoom transform has already held still for two frames at its unfitted value
(`matrix(1,0,0,1,0,0)`). A test that reads pin positions or clicks coordinates then works
on the pre-fit canvas, and every pin moves under it a moment later.

A stable transform is therefore not a settled canvas. Every `ZoomPanContainer` (harness and
studio alike) carries `data-hw-fit-pending` and gets `data-hw-fit-done` two frames after it
answered the client's first viewport report, so after the fit that answer requested; a canvas
with no fit is marked after the report alone. `nav.wait_for_canvas_settled` waits for that
stamp before it watches the transform. A chunked load fits once more after its last chunk,
after the stamp.

Uniform CPU load does not reproduce this; delaying the harness server's event handling does.
