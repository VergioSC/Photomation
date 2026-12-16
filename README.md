# Photomation

A photo culling and editing tool. Point it at a folder of photos and it sorts
them into keepers and rejects by sharpness, so you don't hand-review a few
hundred frames after a shoot.

**Originals are never modified.** Photos are only ever read and copied with
`shutil.copy2`; nothing in `input/` is moved, renamed or deleted.

## How the culling works

Three things are measured per photo, not one.

**Sharpness**, the variance of the Laplacian — see below.

**What the frame is**, as a 64-bit difference hash: whether each cell is
brighter than the one to its right. That survives exposure changes, resizing
and JPEG noise but differs sharply between two different scenes, which is
exactly the question *"is this the same shot again?"*. Runs of consecutive
photos within 10 bits of each other are one burst, and the sharpest frame of
each is the pick. Consecutive on purpose: two similar frames from opposite ends
of a shoot are two photographs, not a burst. The threshold came from a real
shoot — five frames of one scene sat 2–8 bits apart and every unrelated frame
was 23 or more. On that shoot of 56 photos it finds **12 bursts and 40
redundant frames**, turning a 56-decision cull into 16.

**Exposure**, the share of the frame crushed to black or blown to white.
Sharpness cannot catch these: a clipped edge is still a hard edge, so a frame
that is simply black can score well.

Culling is a judgement made dozens of times in a row, and a grid thumbnail
cannot show you whether a frame is sharp. Open any photo and judge it with the
keyboard: **K** keeps, **X** bins, **U** undoes, and each moves straight to the
next photo with it already on screen. Arrows move without deciding.


Blur is measured as the **variance of the Laplacian**. The Laplacian is a
second-derivative edge filter: it responds strongly where brightness changes
quickly. A sharp photo therefore produces a wide spread of edge responses and a
high variance, while a blurry photo is comparatively flat and scores low.

Two details make the score trustworthy:

- **Size normalization.** Every photo is shrunk so its longest side is 1000px
  before scoring. Without this, a 48MP file and a 12MP file of the same scene
  score very differently and no single threshold could serve both.
- **Never enlarging.** Photos already at or below 1000px are scored as they are.
  Enlarging interpolates new pixels, which smooths real edges away: a sharp
  600px test photo scores ~958 natively but only ~94 when enlarged to 1000px,
  which would wrongly reject it.

Large JPEGs are decoded at a reduced size by libjpeg where that still leaves at
least 1000px on the long edge. Measured, this is 1.1–1.5x faster and shifts
scores by under 1% in the range near the threshold, with no verdict changes.

## Setup

Requires Python 3.14 (developed against 3.14.6).

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Usage

### The web dashboard

```bash
.venv/bin/python app.py
```

Then open <http://127.0.0.1:5000>. The dashboard scores every photo **once** and
sends the scores to the browser; the threshold slider re-sorts them client-side,
so tuning is instant rather than needing a rescan. Nothing is written to
`output/` until you press **Apply & copy**.

**Add photos by dragging them onto the page** (or pressing Choose photos).
They are copied into the input folder; your originals are not moved. Finished
photos come back out through **Download zip**, so neither end of the job needs
a file manager.

Each card shows the capture settings, because they explain most low scores:
a 1/25s hand-held frame is soft for a reason. The **⤢** button opens the photo
large, since you cannot judge focus from a thumbnail — which is the whole
question this page is asking.

**Click any photo to overrule the threshold.** Clicking cycles it between
following the slider, forced keep, and forced reject, and a badge shows which.
This matters because the score measures the whole frame: a sharp photo of an
empty sky scores low, and dragging the threshold to rescue it drags every other
photo with it.

It also draws a score distribution so you can see where your keepers and rejects
separate, and put the threshold in the gap. The chart's axis is square-root
scaled: sharpness scores are heavily right-skewed, and on a linear axis a single
very sharp frame crushes every other photo into the first bin — which is exactly
where the threshold lives.

The server binds to `127.0.0.1` by default, so it is not reachable from your
network. It reads your local photo folders, so keep it that way unless you have
a reason not to.

### Colour grading

Put a `.cube` LUT in `luts/`, then:

```bash
.venv/bin/python grade.py                  # the only .cube in luts/
.venv/bin/python grade.py luts/warm.cube   # a named one
.venv/bin/python grade.py warm.cube input  # and a different source folder
```

Reads from `output/keep/` by default, so you grade what survived culling, and
writes to `output/graded/`.

A 3D LUT is a cube of colours: split red, green and blue into N steps and the
file holds the output colour at each of the N&sup3; grid points. A real pixel
almost never lands on a grid point, so its colour is mixed from the eight points
around it (trilinear interpolation). `cv2.LUT` only does 1D 256-entry tables, so
this is done in numpy.

Two limits worth knowing. Graded copies are written as JPEG and **do not carry
EXIF** across. Grading a RAW file grades the camera's embedded preview, not the
sensor data.

### The editor

The **Edit** page is a photo editor. Pick a photo from the filmstrip, move the
sliders, and the preview updates live:

| Group | Controls |
|---|---|
| Film recipe | One-click presets that fill in every slider below |
| Crop | Original / 1:1 / 4:5 / 3:2 / 16:9, auto crop, full frame |
| Look | Film simulation, LUT, and how strongly to mix the LUT in |
| Light | Dehaze, black point, white point, exposure (EV), contrast, highlights, shadows |
| Selective | Sky brightness, ground brightness, sky contrast |
| Colour | Temperature, tint, vibrance, saturation |
| Detail | Noise reduction, clarity, sharpen, structure, grain, vignette |
| Export | Resize the longest side, or keep the original |

### Film recipes

A recipe is a named preset. Clicking one **fills in the sliders** and then gets
out of the way, so you can take a look as a starting point and move anything
you disagree with. Touching any slider deselects the recipe, because the result
is no longer that recipe.

Each preset in the list carries **a thumbnail of the photo you are editing**
under that look, because a name tells you nothing about what it will do to your
photo. All 27 tiles arrive as one image that the page slices up, so the whole
list costs about as much as a single preview rather than 27 requests queueing
behind each other.

A selected preset also gets a **strength** control, which mixes between what
the sliders held before it and the preset itself. At 100 it is the preset as
written; at 40 it is a suggestion. The film simulation is diluted along with
the numbers.

Presets come in two groups:

- **Film** — twelve looks spanning slide film, portrait negative, cinema stock
  and four black-and-white stocks.
- **Photographer** — fifteen looks built from how well-known photographers
  actually worked: Adams' Zone System range and red-filtered skies, Moriyama's
  blown, grainy *are-bure-boke*, Avedon's high-key white, Salgado's luminous
  monochrome, Eggleston's dye-transfer reds, Man Ray's solarization. Several
  carry their own crop, because the format is part of the look — Arbus is
  square, Avedon is a tall portrait.

They live as JSON in `recipes/`, so adding your own means dropping a file in.
A preset can be written in camera terms (`settings`) or directly in this
editor's own slider names (`adjustments`); give both and the sliders override
the camera settings.

```json
{
  "name": "My Look",
  "notes": "What it is for.",
  "settings": {
    "film_simulation": "Classic Chrome",
    "dynamic_range": 200,
    "highlight": 0, "shadow": 2, "color": 2,
    "sharpening": 1, "clarity": 3,
    "grain": "Weak, Small",
    "color_chrome": "Strong",
    "white_balance": {"mode": "Daylight", "red": 2, "blue": -5},
    "exposure_compensation": 0.67
  }
}
```

Those field names follow the way Fujifilm shooters write recipes down, so a
recipe you find elsewhere can be typed straight in. There is an importer for
exactly that:

```bash
.venv/bin/python import_recipe.py "Kodachrome 64"      # paste, then Ctrl-D
.venv/bin/python import_recipe.py "Velvia" recipe.txt
```

It reads `Field: value` lines in any order, understands `+2/3` fractions and
`Daylight, +2 Red & -5 Blue` white-balance shifts, and ignores anything it does
not recognise.

**These are approximations.** A camera recipe is a set of instructions the
camera applies to sensor data as it builds a JPEG. Photomation works on a photo
that has already been through that, so a recipe here reproduces the *character*
of a look, not the same processing. Two sign conventions are worth knowing: a
camera's `Shadow +2` makes shadows darker, while the Shadows slider here lifts
them, so the sign is flipped on import; `Highlight` is not flipped.

The film simulations themselves are approximations too, each built from a
channel mixer, a tone curve and a saturation setting, with the monochrome ones
using their own channel weights (which is what gives different black-and-white
films their different skies and skin tones).

### Your work is on disk, not in the tab

Edits are written to `output/edits.json` as you make them, beside the photos
they describe, and loaded before the first photo opens. Closing the page, a
reload or a crash no longer costs the afternoon. They are written to a
temporary file and renamed, because a half-written file here would lose
everything. Leaving the Edit page with unexported edits asks first, and offers
to export and then go.

**Export this one** writes just the photo on screen and deliberately does *not*
clear `output/graded` first — exporting one frame must not throw away the
fifty-five already done. **Bin this one** moves a photo out of the keepers
without going back to Cull and starting the sort again.

### Nothing is deleted, so empty the trash yourself

Every destructive action in Photomation moves files to `output/.trash` instead
of deleting them. That folder therefore only grows — it reached 702MB on the
machine this was written on. The **Empty trash** button on the Cull page says
how much is in there and is the one genuinely unrecoverable action in the app,
which is why it has its own confirmation.

### Every photo keeps its own edit

Opening a photo in the filmstrip loads that photo's edit. Change a slider and
it belongs to that photo only; a blue dot on the thumbnail marks the ones that
carry an edit. **Copy to all** gives every photo the edit currently on screen.

On export, photos you never opened are auto-adjusted on the way past (while
**Auto on open** is ticked), so a whole shoot comes out sensibly rather than
untouched. The summary tells you how many were handled that way.

### Auto adjust

**Auto adjust** analyses the photo and fills in the Light and Colour sliders;
with **Auto on open** ticked it runs by itself each time you open a photo.
**Auto crop** also suggests a crop. Both leave everything adjustable, and the
panel lists what it did and why, so the numbers are not a black box.

### Thinking like a photographer

Before any slider moves, the photo is judged against what it will actually
tolerate, using the **exposure triangle** the camera recorded — aperture,
shutter speed and ISO — together with what the pixels show. That decides what
is worth attempting:

| What it reads | What it concludes |
|---|---|
| ISO | Lifting shadows amplifies noise. ISO 400 gets full latitude; ISO 10000 is capped to a fraction of it. |
| Clipped highlights | Pure white has nothing underneath. Recovery is capped and the photo is not brightened further, because chasing blown highlights only turns white into grey. |
| Shutter vs focal length | Below the 1/focal-length rule, camera shake is likely. Sharpening is held back: it cannot undo movement, only make the smear crunchy. |
| Aperture | A wide aperture means a soft background is probably deliberate, not a fault. |
| Exposure compensation | If you dialled in ±⅔ of a stop, you meant it, so auto exposure barely moves. |

Each decision is reported in plain words, and when a limit actually bites it
says so: *"Shadows lifted 45: 32.7% of the frame was crushed to black"*,
then *"Shadow lift held to 22 instead of 45 to keep noise down."*

**Nothing is trusted until it has been rendered.** Each step above protects its
own number, but they stack — exposure, the white point, contrast and the
selective foreground lift each push the bright end a little, and together they
go over even when no single one of them would. So the finished recipe is
rendered small and measured, and walked back until it clips no more of the
frame than the photo started with. It gives up the white point first, then
rolls the bright end down, and only then touches exposure, because recovering
highlights darkens what is near clipping while cutting exposure darkens the
whole photo. On the four sample frames, blown highlights land at 0.00–0.03%
against 0.00–0.16% before any editing. Without this pass one of them reached
3.41%, which is what overexposure looks like as a number.

This is image analysis, not a neural network, and nothing leaves your machine:

| Step | How |
|---|---|
| White balance | Averages the *near-neutral* pixels only. Plain grey-world assumes a scene averages to grey, which turns a blue sea brown; the pixels that are already close to neutral are the ones whose colour really is the light. |
| Exposure | Aims the median brightness of the **subject** at a normal midtone, but only moves 60% of the way. Tones already crushed to black hold nothing to rescue, and specular highlights are meant to be white, so neither gets a vote: letting them vote is what blew out a shop interior where a third of the frame was black shelving. A dusk photo is also meant to be dark, which is why the move is damped. |
| Contrast | Measures how much of the tonal range the photo actually uses and stretches it only if it is sitting in a narrow band. |
| Shadows / highlights | Measures how much is clipped at each end and recovers only that much. |
| Crop | Finds the busiest part of the frame by edge density, frames it on a rule-of-thirds line, and keeps 85% of the picture — a tightening, not a recomposition. |
| Haze | Measured, then removed. See below — this is the single biggest change on a distance shot. |
| Black & white points | A photo whose darkest pixel is grey looks washed out however much contrast you add. |
| Noise | Set from ISO. A clean ISO 400 file gets none; ISO 10000 gets a firm clean-up. |
| Vibrance | Only on a clean file and a dull scene. Vibrance pushes the weakest colours hardest, which is exactly where noise lives. |
| Sharpening | Only within what the capture allows, and only when there is fine detail present to bring out. |

### Selective editing

Every other adjustment here is global: it moves all the pixels. That is why
darkening a sky for drama also buries the sand in front of it. A human editor
does not work that way — they darken the sky *and* lift the foreground,
because they know which is which.

`masks.py` works out soft masks for sky, foreground and subject, from the
things that actually make sky look like sky: it sits at the top of the frame,
it is smooth where land is textured, it is brighter than what is under it, and
it leans cool rather than warm. None of those is decisive alone — a white wall
is smooth and bright too — so they are scored together, and the result must
connect to the top edge, since sky with ground above it is not sky. On the
sample photos this finds 17–40% sky outdoors and **zero indoors**.

Auto then measures how much brightness the ground actually *lost* during the
global edit — dehaze and contrast both take light out of the darkest part of a
frame — and puts most of it back. That is a better guide than the sky-to-ground
gap, which only says a split might help, not how much.

No model, no download, about 70 ms. `masks.analyse` takes a `backend`
argument so a neural segmentation model can be placed behind the same
interface later, for real per-class masks (person, skin, vegetation).

### How the picture is actually made

Two things are done the way an editor does them rather than the obvious way.

**Shadows and highlights move along curves that cannot clip or invert.** The
obvious version — add a fixed amount wherever a mask says "this is dark" —
fails in two ways that cannot be undone afterwards. It clips: lifting
highlights pushed 0.90 and 0.97 both to pure white, so two tones became one
pixel value. And it inverts: recovering highlights left 0.97 *darker* than
0.90, because the mask grew faster than the tone it was subtracting from,
which reads as posterised mush in a sky. Each direction is now monotonic and
bounded by construction — the amount a pixel moves is multiplied by the room
it actually has left — so black stays black when crushing, white stays
reachable when lifting, and all nine steps of a test ramp survive every
extreme in the right order.

**Every radius is a share of the frame, not a count of pixels.** A blur radius
measured in pixels means different things at different sizes, so a slider set
by eye on the preview came out wrong in the export. Measured on a 3120px
photo: grain at 60 added 10.6× the fine detail at preview size and 1.7× in the
export; sharpening 2.7× against 1.6×. Radii are now defined against a 1000px
reference and scaled, and export resizes *before* editing rather than after,
so the file matches what the preview promised.

**Contrast is an S-curve, not a multiplier.** Scaling the distance from mid
grey drives darks below zero and brights above one, where they clip. At a
routine +27 that flattened everything under 10% brightness into a single
black, which turned a dusk beach into a silhouette. The curve now steepens
through the midtones and rolls off at both ends, so pure black stays black,
pure white stays white, and no tone is thrown away.

**Haze is removed before anything else, using the dark channel prior.** In a
clear outdoor photo, almost every small patch contains something very dark in
at least one colour channel — a shadow, a dark surface, a saturated colour.
Haze adds a grey veil of scattered light, so that darkest value rises, and how
far it has risen says how much haze lies between the camera and that patch.
Subtracting it in proportion is what flat, milky distance shots actually need;
a contrast slider never fixes them, because haze is *added light*, not low
contrast. Measured on a sample frame, the veil fell from 78 of 255 to 29.

Because removing haze takes light away, the scene is dehazed *first* and
everything else — exposure, tone, levels — is then measured on the dehazed
version. Measuring before it comes off left correctly de-hazed frames two
stops too dark.

**Noise is removed before anything amplifies it.** Raising exposure, adding
contrast and pushing saturation all make existing noise louder, and cleaning
afterwards cannot undo that. Colour noise — the speckle in shadows — is
handled first and cheaply, by smoothing only the colour channels and leaving
brightness alone, because detail *is* brightness. Luminance noise costs
sharpness to remove, so it is only touched at higher settings. On an ISO 10000
frame this brings colour speckle down to roughly ISO 400 levels.

There is no face detection: OpenCV 5 removed the Haar classifier API, and its
replacement needs a model file downloaded into the project. Edge density finds
portrait subjects well enough, because eyes, hair and clothing carry far more
detail than a backdrop.

**On putting a neural network in here.** A generative model — the kind that
"enhances" a photo by redrawing it — is the wrong tool, and not because of
cost. It invents detail that was never in the frame: on a bookshop interior it
redraws faces and turns the text on book spines into plausible gibberish. That
is fabrication, not editing, and it makes the export useless as a photograph.
A *discriminative* model, which only labels pixels and never paints any, would
be a genuine addition: it could lift the people out of shadow without lifting
the wall behind them. `u2netp` was measured for this (4.4MB, loads in
`cv2.dnn`, 163ms at 320×320). It isolated an island cleanly but found only
1–4% of two busy interiors as a vague blob — correct behaviour for a model
built to find one subject on a simple background, and not yet worth the
download.

**An exported photo keeps its camera data.** Camera, lens, date, ISO, shutter
and aperture are carried across, so the result can be captioned and sorted.
Two tags are deliberately left behind: the orientation flag, because the image
has already been rotated upright and a viewer applying it again would lay the
photo on its side, and the embedded preview thumbnail, which still shows the
*unedited* photo and is what a file browser displays. Exports are also written
at full colour resolution (4:4:4) rather than JPEG's usual half, which nobody
notices on a snapshot and everybody notices as a soft fringe along a saturated
edge in a graded one.

Double-click a slider to reset just that one; **Reset edits** clears them all.
**Undo** and **Redo** step through committed changes (`Cmd/Ctrl+Z`, add Shift to
redo), and **100%** toggles the stage to real pixels (`Z`) — judging sharpening
or noise on an image fitted to the window is guesswork.
Tick **Compare** for a side-by-side against the original. **Export all** applies
the same edit to every kept photo at full resolution, then **Download zip**
gives you the lot.

Two things are done properly rather than quickly. Exposure and white balance
are applied in *linear light*: a JPEG stores sRGB values, which are bent so
dark tones get more of the range, and doubling the stored number does not
double the light. Those two controls undo the bend, do their work, and reapply
it, so `+1 EV` really is one stop. Contrast, saturation and LUTs are judged by
eye on the final picture, so they are applied to the display values, which is
where they are designed to work.

Vibrance is not a weaker saturation: it measures how colourful each pixel
already is and pushes the dull ones hardest, so skies and clothing gain
without skin tones going lurid.

Previews are sized for the screen. CSS pixels are not screen pixels on a
Retina display, so the browser asks for the stage size multiplied by the device
pixel ratio; a fixed 480px thumbnail was being blown up about three times and
looked pixellated. Requested sizes are snapped up to fixed steps, so the cache
holds a handful of files per photo instead of one per window width.

While a slider is moving the preview renders at 700px for speed, then
re-renders at full size about a quarter of a second after it stops, so dragging
stays responsive and the picture you judge is sharp. A LUT that
cannot be parsed is listed with the reason rather than silently skipped.

### Tests

```bash
.venv/bin/python tests/run_all.py        # everything
.venv/bin/python tests/test_edit.py      # or one file at a time
```

Plain asserts, no test framework. Covers the `.cube` parser, an identity LUT
that must change nothing, a check that red and blue are not swapped between
OpenCV's BGR and the file's RGB, and the URL traversal guard. The editor tests
check that one stop of exposure doubles the light, that vibrance spares
already-saturated colour, that shadows and highlights only move their own end
of the range, and that LUT strength blends.

Three of them exist because something went wrong and must not come back: that
the tone controls never invert the order of tones or fuse two tones into one,
that a detail slider means the same thing at 500px and at 2000px, and that
auto never pushes a frame to white in order to brighten it.

### The command line

```bash
# Put photos in input/, then:
.venv/bin/python cull.py           # default threshold: 100
.venv/bin/python cull.py 250       # stricter: demands sharper photos
```

Output:

```
Culling 4 photo(s) from input/ with threshold 100

  REJECT        6.2  DSC_0012.jpg
  KEEP       1660.7  DSC_0013.jpg
  SKIP               notes.dng  (RAW decode failed: ...)

Summary: 1 kept, 1 rejected, 1 skipped (threshold 100)
Scores ranged 6.2 to 1660.7 - use these to tune your threshold.
```

Copies land in `output/keep/` and `output/reject/`. Both folders are cleared
first, so a photo that changes side cannot end up in both — but nothing is
deleted: anything already there is moved to `output/.trash/`. These folders
look like a safe place to drop a favourite, and erasing one would be
unrecoverable. `input/` is never touched.

## Choosing a threshold

The default of 100 is a starting point, not a universal answer — absolute scores
depend on your camera, lens and subject matter. Tune it from real data:

```bash
.venv/bin/python cull.py | sort -k2 -n     # scores, ascending
```

Look for the gap between the photos you would keep and those you would bin, and
set the threshold inside it. Then check `output/reject/` for anything sharp that
was wrongly rejected.

**Known limitation:** this measures edge energy across the whole frame, not
whether your subject is in focus. A portrait with heavy bokeh, a minimalist shot
with lots of empty sky, or a low-contrast foggy scene all score low while being
perfectly sharp. A busy, textured snapshot scores high even when slightly soft.
Expect to tune per shoot rather than finding one permanent number.

## Supported formats

| Format | Extensions | Notes |
|---|---|---|
| JPEG | `.jpg` `.jpeg` | Reduced-size decode where possible |
| PNG | `.png` | |
| HEIF | `.heic` `.heif` | Default iPhone format, via `pillow_heif` |
| RAW | `.cr2` `.cr3` `.nef` `.arw` `.dng` `.raf` `.orf` `.rw2` `.pef` `.srw` | Scored from the embedded JPEG preview |

RAW files are scored from the preview the camera embedded, which is far faster
than demosaicing the sensor data and is the image the camera showed you. That
preview carries the camera's own sharpening, so RAW scores are not directly
comparable with JPEG scores — compare within a format. If a RAW has no usable
preview, it falls back to a half-size demosaic.

Unreadable or unsupported files are reported as `SKIP` with a reason; they never
abort the run.

## The interface

The app wears a Watch Dogs 2 / DedSec skin in blue: true black, one electric
blue (`#29abe2`) and white, plus Windows-95 dialog grey. That is the entire
palette. Monospace throughout, hard edges and no rounded corners, 1-bit
chequer dither instead of halftone, scanlines, chromatic-split glitch
headings with a white stroke, torn-paper section dividers, a paint drip under
the hero, rotated wheatpaste stickers, and system-dialog boxes for anything
the app has to tell you.

One rule overrides the whole aesthetic, and it is in the stylesheet as a
comment: **nothing textured, tinted or glowing goes over a photograph.** Every
image — grid thumbnails, the editor stage, the before/after pair, the
full-size viewer — sits on a flat neutral dark surround with no filter on the
image element. Judging exposure and colour against a neon surface is
impossible, and judging them is the entire point of the app. The chrome is
loud; the picture is not.

The glitch effect is decorative only and is switched off under
`prefers-reduced-motion`.

## Project layout

```
cull.py            scoring + CLI culling
lut.py             .cube parser and trilinear interpolation
edit.py            exposure, white balance, tone, colour, film looks, grain, crop
auto.py            automatic analysis and photographic judgement
masks.py           sky / foreground / subject masks for selective edits
exif.py            reads the exposure triangle from a photo
recipes.py         film recipe presets and the recipe importer
import_recipe.py   CLI: turn a written-out recipe into a preset
recipes/           preset JSON files
grade.py           CLI colour grading
tests/             runnable asserts
app.py             Flask routes: landing page, dashboard, JSON/SSE API
config.py          all paths, from environment variables
storage.py         photo access behind an interface (swap in S3 later)
templates/         landing page, dashboard and grade page
static/            stylesheet and dashboard JavaScript
Dockerfile         container image
requirements.txt   pinned dependencies
input/             your photos (gitignored - image data stays out of git)
output/keep/       copies that passed
output/reject/     copies that failed
luts/              .cube colour-grading LUTs
.cache/            generated thumbnails (gitignored)
```

## Configuration

Every path is an environment variable, so nothing is hardcoded and the app moves
to a container or a mounted volume without code changes:

| Variable | Default | Purpose |
|---|---|---|
| `PHOTOMATION_INPUT` | `input` | folder to read photos from |
| `PHOTOMATION_OUTPUT` | `output` | where keep/reject copies are written |
| `PHOTOMATION_LUTS` | `luts` | `.cube` LUTs |
| `PHOTOMATION_CACHE` | `.cache` | generated thumbnails |
| `PHOTOMATION_HOST` | `127.0.0.1` | bind address |
| `PHOTOMATION_PORT` | `5000` | port |
| `PHOTOMATION_THRESHOLD` | `100` | starting threshold |

## Running somewhere other than this laptop

`storage.py` is an interface, not a folder reader, and `storage_s3.py` is the
second implementation of it:

```bash
pip install boto3                       # kept out of requirements.txt: ~80MB
export PHOTOMATION_STORAGE=s3
export PHOTOMATION_S3_BUCKET=my-bucket
export PHOTOMATION_S3_PREFIX=shoots/2026-11/     # optional
```

It syncs the bucket into the working folder and is then a `LocalStorage` over
it, because rawpy, pillow-heif and the EXIF reader all open files by path. That
is also how an image service really works: pull the object, do the work, push
the result. Sorted photos go back up under `keep/` and `reject/`. Credentials
are never read by this app — boto3 takes them from the environment, `~/.aws` or
the instance role.

### A password, before anything is published

`/api/upload` accepts files from whoever can reach the port. That is harmless
on `127.0.0.1` and an open file-upload endpoint anywhere else, so:

```bash
export PHOTOMATION_PASSWORD=something-long
export PHOTOMATION_USERNAME=photomation     # optional, this is the default
```

Every route is then behind HTTP Basic — not only upload, because a thumbnail is
somebody's photograph too. **The app refuses to start on a non-loopback host
without a password**, and refuses before it touches anything, so a misconfigured
start costs nothing. The single exemption is `/api/health`: an orchestrator has
no credentials and should not be given any, and it stops reporting the input
path once a password is set.

### CI

`.github/workflows/ci.yml` runs `tests/run_all.py` on every push, separately
imports every module — a bad import in one no test touches would otherwise only
show up when someone opened the page — then builds the image and checks the
container answers.

## Running in a container

```bash
docker build -t photomation .
docker run --rm -p 5000:5000 \
    -v "$PWD/input:/data/input:ro" \
    -v "$PWD/output:/data/output" \
    -v "$PWD/luts:/data/luts:ro" \
    photomation
```

Mounting `input/` and `luts/` read-only is worth doing: the app only ever reads
them, so the container has no business writing there.

The image is about 518 MB and has been built and run end to end - scan, apply
and grade all work against mounted folders. It uses `opencv-python-headless`,
which skips the `libGL` system libraries the GUI build needs; that removes the
`apt-get` layer and roughly 320 MB. Nothing here opens a window, so the GUI
build earns nothing. The trade: `cv2.imshow` is not available if you ever want
it for debugging.

The image also installs `requirements-aws.txt` (boto3), so it can read a shoot
from S3 out of the box — set `PHOTOMATION_STORAGE=s3` and
`PHOTOMATION_S3_BUCKET`, with credentials from the usual AWS chain. A local run
never touches boto3; it rides along only because the deployed image is the one
that reaches a bucket.

## Roadmap

- [x] Blur-based culling
- [x] Web dashboard with live threshold tuning and per-photo overrides
- [x] LUT (`.cube`) colour grading with trilinear interpolation
- [x] Grading in the dashboard
- [x] Upload and download in the browser
- [x] Exposure, white balance, tone and colour controls
- [x] Film recipes, film simulations, grain and clarity
- [x] Automatic adjustment and crop suggestion
- [x] Per-photo edits, EXIF-aware limits
- [x] Photographer-style presets
- [ ] Selective local edits (Snapseed-style control points)
- [x] Deployment (Docker image builds and runs end to end)
