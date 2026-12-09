# Recording the presentation as a video

Give this checklist to the user when the deck has to be handed in as a video.

## Before recording

- Build with notes: `deck.py build talk/` writes `build/notes.docx` with the time of each slide
  and the total per speaker. Rehearse once aloud with a timer: real speech is often 10 to 20 %
  slower than the estimate.
- Open `build/index.html` in Chrome or Edge, press **F** for fullscreen and **S** for the
  speaker view. Put the speaker view on a second screen, or next to the camera if there is only
  one screen (the recording captures the deck window only).
- Hide the mouse pointer unless you point at something; the cues in the notes say when.
- Turn off notifications. Close the other tabs.

## Tools

- **OBS Studio** (free, Windows, macOS, Linux): "Window capture" of the deck window, 1920x1080,
  30 fps, MP4. Add the webcam as a small corner if the teacher wants to see the speakers.
- **PowerPoint**: if the deck was exported with `--pptx`, "Record" records narration slide by
  slide, with the notes on screen, and exports an MP4.
- Windows: Win+Alt+R (Xbox Game Bar) records the active window. macOS: Cmd+Shift+5.

## Several speakers

- Each speaker records their own slides (the ranges in deck.json), then the clips are joined
  in order (Clipchamp, iMovie, DaVinci Resolve, or `ffmpeg -f concat`).
- Say the hand-over out loud: "Ben will now present the results."

## Audio

- A headset or phone microphone close to the mouth is better than a laptop microphone.
- Record a 10 second test and listen to it before the whole take.

## Delivery

- Upload as "unlisted" (YouTube) or with a share link (Drive, OneDrive) that works without
  logging in; open the link in a private window to check.
- Put the link in the report, the README and the submission form.
