# UI smells

Eight patterns that mark a UI as generated without a decision behind it, from
[LLM UI Smells](https://gist.github.com/birep/bb865b2799d3f86d55fde62d7911afbb). `compost:verify`
reads this after it has screenshotted the changed screens ([frontend](frontend.md)), and the
Standards reviewer reads it when a diff changes UI files. The one question behind all eight: does
this element tell the user what the thing is, where they are, what state it is in, or what to do
next? If it only shows that its maker knew how to make it, it is a smell.

A smell is a `minor` finding, never a blocker. It becomes a blocker only when the repo's own
design doc or an AC-N forbids it (`DESIGN.md`, `PRODUCT.md`, a Frontend bullet). A project's design
doc that names a choice and gives the reason overrides a smell: a site that chose serif on warm
paper on purpose has not committed smell 8.

## The eight

1. **Eyebrows.** A tiny uppercase, letter-spaced (often monospace) label above a heading or card
   that repeats or decorates it: `01 // OVERVIEW`, `PLUGIN` over a plugin's name. Fine for a
   serial number or real terminal output. Fix: delete it.
2. **Leakage.** Copy about how the thing was built or briefed, not about the user's task:
   "processed locally in your browser" on an internal tool, a database field turned into a button
   label, the server's state ("not processed yet") worded as the person's. Fix: audit every string
   as the user reads it.
3. **Telemetry badges.** `LIVE`, `ACTIVE`, `VERIFIED`, `SYNCED` pills, and pulsing dots, on a state
   that is always true. A badge marks an exceptional or in-flight state (`ERROR`, `3 items
   left`). Static chips that carry data (a role, a version, a category the page filters by) are not
   this smell. A pulse with no background work behind it is the clearest sign.
4. **Purple monoculture.** The default indigo-violet primary (`#6366f1`, `#8b5cf6`), diagonal
   gradients, blurred gradient blobs, glassmorphism. Fix: neutrals plus one chosen accent, flat
   fills.
5. **Card inception.** Bordered, shadowed, rounded boxes inside boxes, or a grid of identical cards
   where a list would read better; tabs and pills hanging off a card's edge. Fix: separate with
   spacing, hairlines, and type scale; make the primary area large and the rest compact.
6. **Emoji and icon decoration.** An emoji or icon in front of every heading, nav link, or bullet.
   Fix: none in headings and controls; icons only from one consistent set and only where they add
   meaning.
7. **Marketing copy.** Elevate, supercharge, unleash, streamline, empower, unlock, transform,
   seamless, intuitive, cutting-edge; taglines that sell the screen to the person already using it;
   a hint that repeats its button; a disabled button labelled with an instruction. Fix: plain nouns
   and verbs for what the screen does.
8. **Tasteful-AI palette.** The over-correction from smell 4: cream or oatmeal background, a
   high-contrast editorial serif with a monospace, terracotta, clay or sage accents, decorative
   `//` on headings. Judge it against the medium: a writing site may mean it, an inventory tracker
   should not look like an apothecary catalogue. Flag it only when the project's design doc does not
   justify it.

## Which can be checked by a script

Smells 3 (animation), 4, 6 and 7 are properties of the rendered page, so check them there instead
of by eye, with the Playwright page the screenshots came from:

```js
const found = await page.evaluate(() => {
  const root = document.querySelector('main') || document.body;
  const text = root.innerText.toLowerCase();
  const all = [document.documentElement, ...document.querySelectorAll('*')];
  const style = (e) => getComputedStyle(e);
  return {
    emoji: [...text.matchAll(/\p{Extended_Pictographic}/gu)].map((m) => m[0]),
    marketing: ['elevate','supercharge','unleash','streamline','empower','unlock','transform',
      'seamless','intuitive','cutting-edge'].filter((w) => text.includes(w)),
    gradients: all.filter((e) => /gradient/.test(style(e).backgroundImage)).length,
    blur: all.filter((e) => /blur/.test(style(e).backdropFilter || '')).length,
    animated: all.filter((e) => style(e).animationName !== 'none' && e.offsetParent !== null)
      .map((e) => `${e.tagName}.${e.className}:${style(e).animationName}`),
  };
});
```

Any non-empty field is a candidate, not a verdict: read the element before calling it a smell
(an animated spinner for real loading is fine; a word inside a quoted blog title is not copy).
Smells 1, 2, 5 and 8 need a reader: look at the screenshot and the template.

## What it does not cover

Contrast, keyboard use, focus, and small screens. A UI can pass all eight and still fail a user;
those belong to the AC-N and the project's own accessibility gate.
