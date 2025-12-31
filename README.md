# WhiteSpace

WhiteSpace is a small Python tool that adds **aspect-ratio-specific backgrounds and optional borders** to photos to make posting them together **Instagram-friendly**—without ever scaling up your originals.

The key design goal is: **your photo is never resized** (unless you opt into the multi-image “match ratio” scaling mode). The **background (canvas) grows** to meet the requested aspect ratio and “photo occupancy” settings. If you set occupancy above 100%, the tool **center-crops** the photo (still without scaling). Borders are drawn after the canvas/layout is computed and never shrink the photo.

---

## Features

- **Single / Batch mode**: Process one or many JPG/JPEG images to a consistent target aspect ratio.
- **Multi-image mode (one canvas)**: Combine 2+ images onto one canvas, stacked vertically or horizontally, with configurable spacing and optional scaling mode.
- **Live preview**: Both tabs render a WYSIWYG preview (downscaled for responsiveness) with your current settings.
- **No photo upscaling** in default modes: Originals keep native pixels; occupancy > 100% crops instead of scaling. (Optional controlled downscale in multi-image “match ratio” mode.)
- **Photo occupancy (%)**: Controls how much of the limiting axis the photo fills (excluding border). <100% → more whitespace; =100% → touches frame on limiting axis; >100% → center-crops to fit.
- **Border width (%)**: Percentage of the canvas width. Borders draw around the photo and do not change canvas size or photo size; they can clip if oversized.
- **Background & border colors**: Pick any colors via color wheels (persistent).
- **Aspect ratio input**: `4x5`, `4:5`, `1080x1350`, `1.91x1`, etc. Interpreted as ratio only; output dimensions follow your photos + occupancy.
- **Settings persistence**: Remembers colors, aspect ratio, occupancy, border %, destination folder, suffix, and JPEG quality per profile.
- **Progress + logging**: UI progress plus `whitespace.log` in the destination folder for errors.

---

## How it works (core behavior)

### 1) Aspect ratio input
- Accepts `4x5`, `4:5`, `1080x1350`, etc. Values are treated as a ratio only.

### 2) Photo is never scaled (default)
- Input photos are pasted at native pixel size.
- If the computed canvas is larger → background fills extra space.
- If the computed canvas is smaller (only when occupancy > 100%) → the photo is **center-cropped** to fit.
- In **multi-image “match ratio” mode**, images may be **scaled down (never up)** to align cross-axis sizes; see below.

### 3) Photo occupancy (%)
Occupancy is applied to the **limiting axis** (width or height) of the **canvas size computed from aspect ratio + occupancy** (excluding border). The limiting axis is chosen by comparing photo AR to target AR.

**Math (single/batch):**

Given photo `(Pw, Ph)`, aspect ratio `(ArW, ArH)`, occupancy `Occ = occupancy_percent / 100`:

- If `(Pw/Ph ≥ ArW/ArH)` (photo is wider than target): **width is limiting**
  - `CanvasWidth = Pw / Occ`
  - `CanvasHeight = CanvasWidth * (ArH/ArW)`
- If `(Pw/Ph < ArW/ArH)` (photo is taller than target): **height is limiting**
  - `CanvasHeight = Ph / Occ`
  - `CanvasWidth = CanvasHeight * (ArW/ArH)`

### 4) Border width (% of horizontal axis) — applied last, around the photo
- `BorderPixels = round((border_percent / 100) * CanvasWidth)`
- Borders are drawn **after** placement/cropping and **never overlap the photo**.
- Borders **do not affect** photo placement, cropping, or canvas size.
- If too thick, borders may clip against the canvas edges (photo remains unchanged).

**Visual order (outside → inside):** Background (canvas) → Border → Photo

---

## Multi-image mode (one canvas)

Compose 2+ images on a single canvas.

- **Stacking direction**: Determined by the first image vs. target AR (width-limited ⇒ vertical stack; height-limited ⇒ horizontal stack). You can override when using “match ratio” mode.
- **Canvas size**: Based on target AR + occupancy, using the image with the largest limiting dimension.
- **Spacing %**: Center-to-center gap along the stacking axis, as % of the inner stack dimension.
- **Stack offset %**: Shifts all centers along the stacking axis (can be negative).
- **Border**: Same global thickness logic as single mode; drawn per image; may clip if oversized.
- **Ratio modes**:
  - **true_ratio** (default): No scaling; preserves each image’s native pixel ratios. Images may differ in displayed size according to their actual dimensions.
  - **match_ratio**: Downscale-only to match the smallest image on the **cross-axis** (non-stacking axis). Lets you normalize perceived widths/heights. When enabled, you can pick **stack axis** (vertical or horizontal).

---

## Live preview

- Both Single/Batch and Multi tabs render a downscaled preview reflecting:
  - Aspect ratio, occupancy, border %, colors
  - Spacing / stack offset (multi)
  - Ratio mode and stack axis (multi)
- Previews downscale sources for responsiveness but respect the same layout rules used for output.

---

## Output

- JPEG files saved to the chosen destination folder.
- Filenames: original name plus suffix (default `_bordered`).
- Errors are logged to `whitespace.log` in the destination folder.
- JPEG quality is configurable (persisted per profile).

---

## Running locally

### Install
From the repo root:
```bash
python -m venv .venv
# Windows:
.venv\Scripts\pip install -e .
# macOS/Linux:
.venv/bin/pip install -e .
```

### Run
Open the .cmd file, or:
```bash
.venv\Scripts\activate

python run_whitespace.py
```

---

## UI quickstart

- **Single / Batch tab**
  - Set aspect ratio, occupancy %, border %, colors, and destination.
  - Add JPG/JPEG files. Click to preview a specific file.
  - Click **Process Batch** to export all.

- **Multi (One Canvas) tab**
  - Set aspect ratio, occupancy %, border %, colors, spacing %, stack offset %, destination, and output name.
  - Choose ratio mode:
    - **No scaling (true_ratio)**: preserve native size relationships.
    - **Scale to match occupancy (match_ratio)**: downscale to smallest cross-axis; choose stack axis (vertical or horizontal).
  - Add 2+ JPG/JPEG files (order matters for stacking and limiting-axis inference).
  - Live preview updates on changes. Click **Process Multi** to export one composed image.

---

## Notes

- On macOS, double-click behavior for `.py` files depends on file associations; Terminal is recommended.
- Settings are persisted per user (destination folder, colors, occupancy, etc.).
- Dark theme is applied by default to the Tk UI.

---