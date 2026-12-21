# Diagram style

How blog and docs diagrams should look. The reference images are the two in the Sessions launch post:
`static/img/blog/sessions-layers.svg` and `static/img/blog/sessions-flow.svg`, drawn by
`scripts/blog-diagrams.py`. Copy a function from that script to start a new one.

## The look

- **Flat and sharp.** 1px lines on whole pixels, square corners, no shadows, no gradients, no 3D.
- **Grays plus one accent.** Everything is zinc gray. The site's blue marks the one path the reader
  should follow (one message, one save, one new fact). If everything is blue, nothing is.
- **Show the data, not boxes about the data.** Turns are cells in a grid, a document is a block of
  text lines, a fact is a row with its text. Use a real example ("Half cents round the wrong way.")
  instead of placeholder labels.
- **Few words, small type.** Section labels are `MONO CAPS` (JetBrains Mono 600, 11px, muted) with a
  quiet note after them (Inter 400, 12px, faint). Content is Inter 400 at 12–13px; headings Inter 600
  at 13–14px. Labels on arrows are mono 11px in the accent color.
- **Lines are elbows.** Horizontal and vertical segments, a small open arrowhead, a label next to the
  line, never on top of it. A bracket under a group of cells says "these, together".

## Colors

| Role | Light | Dark |
|---|---|---|
| Panel | `#ffffff` | `#111113` |
| Border | `#e4e4e7` | `#27272a` |
| Text | `#18181b` | `#e4e4e7` |
| Muted / faint text | `#71717a` / `#a1a1aa` | `#a1a1aa` / `#71717a` |
| Lines | `#d4d4d8` | `#3f3f46` |
| Cells (3 grays) | `#e4e4e7` `#d4d4d8` `#c4c4c8` | `#27272a` `#3a3a40` `#4a4a52` |
| Card fill | `#f4f4f5` | `#1a1a1d` |
| Accent / accent fill | `#0074d9` / `#e6f3ff` | `#3396e8` / `#0b2338` |

The accent is the site's `--ifm-color-primary` in each theme.

## Files

- Plain SVG, static. A light and a dark file: `<name>.svg` and `<name>-dark.svg`.
- Fonts are embedded (the script fetches Inter and JetBrains Mono from Google Fonts, cut down to the
  characters used), because an image cannot use the page's web fonts.
- 1000px wide, so it fits the blog column at full size.
- In MDX, show both with `ThemedImage`:

  ```mdx
  import ThemedImage from '@theme/ThemedImage';
  import useBaseUrl from '@docusaurus/useBaseUrl';

  <ThemedImage
    alt="What the diagram says, in one or two sentences."
    sources={{ light: useBaseUrl("/img/blog/<name>.svg"), dark: useBaseUrl("/img/blog/<name>-dark.svg") }}
  />
  ```

Regenerate after a change: `python3 hindsight-docs/scripts/blog-diagrams.py`.

## Not yet in this style

The interactive Giotto figures in `figures/*.json` (played by `src/components/Figure`) still use
Giotto's default look. Redraw them in this style when they are next touched.
