# Lekto design system

This document is binding for the web UI. Every page, component and text in `web/` follows it.
`web/README.md` links it. The notes in `.knowledge/architecture/` describe what the views do. This document says how
they look and how they are used. Where the two seem to disagree on looks, this document wins.

Why it is built so: `.knowledge/architecture/lekto-reasons-web-design.md`, from "States" on
`.knowledge/architecture/lekto-reasons-web-design-patterns.md`.

**Changing a rule:** first a decision, then a change of this document, then the code, in
that order. A change that needs something this document does not cover adds it here in the same
pull request. "The component was already like that" is not a reason to keep a deviation.

## Principles

1. **One system.** A need is met by an existing component or token. If none fits, extend the
   component (a variant, a size) and document it here. A one-off copy is not allowed.
2. **Tokens only.** Colours, font sizes, radii and shadows come from `src/app.css`. No hex
   values, no Tailwind palette colours (`red-600`, `zinc-*`), no arbitrary values (`text-[13px]`,
   `rounded-[3px]`) outside the [exceptions](#exceptions).
3. **Quiet paper, one accent.** The ground is warm paper white (dark: deep green-grey). Petrol is
   the one accent: primary actions, links, focus. Lane colours mean state, nothing else.
4. **State is never colour alone.** A lane, a deadline or a check always shows an icon and a word
   as well. In a contrast theme of the system (`forced-colors`) what tells its state by a ground
   has an edge that stays (the knob of a switch, the chosen
   pill of `Segmented`, the dot of a radio), a transparent one where none shows otherwise, and a
   focus ring keeps the outline for that theme (`focus-visible:outline-hidden`). No system
   colours are named.
5. **The phone is a first-class screen.** Every page works at 390 px without sideways scrolling,
   and reflows down to 320 px.
   Targets are 44 px. Nothing depends on hover.
6. **Same thing, same look, same place.** The same action has the same name, the same component
   and the same position on every page.

## Tokens

All tokens are defined in `src/app.css` (`:root` and `.dark`) and mapped to Tailwind in
`@theme inline`. Every colour pair used for text meets WCAG AA (4.5:1) in light and dark mode.
A new token needs a value for both modes and that contrast. Text keeps it where its document is
dimmed for a state: `opacity-60` over a row or card leaves 2.5:1 to 4.6:1 in light mode and 3.1:1
to 5.9:1 in dark mode, so a hidden document, and a relation with one hidden or in the trash, dims
only its preview or its icon; its text stays full, and its mark says the state.

### Colour roles

| Token (Tailwind)                                                          | Use                                                                                                                                  |
| ------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| `background`, `foreground`                                                | Page ground and body text                                                                                                            |
| `card`, `card-foreground`                                                 | Cards, rows, inputs                                                                                                                  |
| `popover`                                                                 | Menus, popovers, dropdowns                                                                                                           |
| `surface`                                                                 | Neutral ground behind panes: the document viewer, field groups                                                                       |
| `muted`, `muted-foreground`                                               | Quiet fills (switch bars), secondary text                                                                                            |
| `secondary`, `accent`                                                     | Secondary buttons, hover fills                                                                                                       |
| `primary`, `primary-foreground`                                           | Primary button, selected state, focus ring (`ring`)                                                                                  |
| `brand`                                                                   | Petrol as text: links, the logo, the active tab. **The only link colour** (not `text-primary`)                                       |
| `panel`                                                                   | The tinted panel of the sign-in page and selected list entries                                                                       |
| `destructive`                                                             | Destructive actions and errors                                                                                                       |
| `border`, `input`                                                         | Lines and field edges                                                                                                                |
| `lane-green`, `lane-yellow`, `lane-red`, `lane-running` (+ `-foreground`) | Document state (done, review, intervene, processing) and anything that shares its meaning: deadline near or passed, success, failure |
| `note`, `note-foreground`                                                 | Notes and tips                                                                                                                       |
| `chart-1` … `chart-5`                                                     | Charts on the page "System" only                                                                                                     |
| `tpl-*`                                                                   | Liquid template highlighting only                                                                                                    |
| `mark-edge`, `mark-light`                                                 | The edge of a mark on a page image (`.mark-glass`)                                                                                   |

**Charts** (`chart-*`): a mark stands at least 3:1 on the card, except the yellow `chart-2`, which
keeps the lane's light tone; the band of a 90th percentile (`chart-5`) about
2:1 on its track and apart from the median. Stacked parts are kept apart by a gap or a line of the
card. Every value a chart shows also stands as text: a chart with a tooltip has a table folded away
below it, "Als Tabelle", the latest first (`ChartTable`).

**Links** take `brand`. One in a sentence is underlined (`underline underline-offset-2`), not only
under the pointer: its colour alone does not tell it from the text beside it. A link that stands on
its own (a title, an action beside a value) is underlined under the pointer.

**Lane tones:** a mark of a lane (badge, chip, step of the processing band, counter) has the lane's
ground, its text in the lane's foreground, and a border in the foreground at low opacity. In light
mode there are no dark fills. One map, `tones.ts`, turns a lane or tone into these classes. Nobody
writes the classes by hand; a text or an icon in a tone's colour takes `TONE_TEXT`. A mark without
text (a step of the processing band, a rail, a bar) is `LANE_MARK`: the ground with the chip's edge,
drawn inside. A small mark (a dot of the timeline, of the counts, of the matrix, `AlertDot`) is
`TONE_DOT`: the ground in a full edge of 1.5 px, `border-dot`. That is the one width of a border
around a box outside Tailwind's scale; an outline without a ground (waiting, skipped) takes it too
(`WAITING_DOT`). A stripe too thin for a ground is `LANE_STRIPE`, a dot with a halo beside a
sentence (the worker, the index) `TONE_HALO`; a lane in a chart takes the colours of `LANE_CHART`.

Tags have their own palette (twelve colours tuned for both modes, or an own `#rrggbb`). `chipLook()`
in `lib/chips.ts` draws it. The text follows the contrast.

## Typography

Fonts: **Geist** (UI) and **Geist Mono** (identifiers, URLs, templates, the text pane), both part
of the build.

The scale is defined in `@theme`. Use these steps only:

| Step (class)  | Size                     | Use                                                                      |
| ------------- | ------------------------ | ------------------------------------------------------------------------ |
| `text-title`  | 1.75rem, semibold, tight | The page title (`<h1>`), only through `PageTitle` (in `PageHeader`)      |
| `text-figure` | 1.875rem, semibold       | A big number on a stat card                                              |
| `text-lg`     | 1.125rem, semibold       | A section (`<h2>`, through `SectionTitle`); a stat card's second number  |
| `text-base`   | 1rem                     | Reading text, dialog titles                                              |
| `text-md`     | 0.9375rem, semibold      | The heading of a card or pane: `Card.Title`, `SectionTitle size="card"`  |
| `text-field`  | 0.875rem; touch 1rem     | What stands in a field ([Fields](#fields))                               |
| `text-sm`     | 0.875rem                 | Default UI text: rows, buttons                                           |
| `text-meta`   | 0.8125rem                | Secondary lines, dense panels (system, processing), small buttons        |
| `text-xs`     | 0.75rem                  | Captions, badges, the eyebrow                                            |
| `text-micro`  | 0.6875rem                | Marks on images (page count), counters in pills                          |
| `text-nano`   | 0.625rem                 | The smallest marks: legends of matrices and files, the smallest initials |

- **Eyebrow** (small uppercase label above a group, e.g. "LENSES", "ZEITRAUM"): the `Eyebrow`
  component (`text-xs font-medium uppercase tracking-wide text-muted-foreground`).
- **Headings in order:** one `<h1>` per page (`PageHeader`), then `<h2>`, then `<h3>`. Do not
  skip a level for the sake of looks: `SectionTitle` and `Card.Title` take a `level` apart from
  their size.
- **Icons** (Lucide) take the steps of their place: `size-3` and `size-3.5`
  in chips and beside `text-xs`, `size-4` beside text and in buttons, `size-4.5` in the menu and
  beside a section's words, `size-5` on their own (an icon button's, a lane's mark); never a
  pixel size of their own. A stroke is Lucide's 2, or 2.2 where an icon stands for a state beside
  words of the same weight.
- **Numbers** in tables, counters and durations use `tabular-nums`. Durations do not wrap
  ("4,2s", "1m 3s").
- **Long words** (German compounds) break with hyphens: titles use `hyphens-auto` and `<html lang>`
  follows the UI language. A title is never cut mid-word without hyphenation. A name somebody gives
  may be one long word, and never sticks out of its box: in a text that wraps it breaks
  (`overflow-wrap` at the `body`, no class of its own), clamped in a column
  that aligns at the start (`items-start`) with `max-w-full` as well; in a row the box gives way
  with `min-w-0`, or its words break with `wrap-anywhere`; a button with a name in it
  wraps, a badge cuts it. Words for a screen reader in a text that is cut off stand in a `relative`
  box there, so that they are cut off with it.

## Radius, borders, shadows

| Role                                                     | Class                       | Token                         |
| -------------------------------------------------------- | --------------------------- | ----------------------------- |
| Buttons, inputs, selects, text areas                     | `rounded-xl`                | `--radius-xl`                 |
| Alerts (`ui/alert`)                                      | `rounded-xl`                | `--radius-xl`                 |
| Small controls and rows, up to 36 px high (see below)    | `rounded-lg`                | `--radius-lg`                 |
| Cards, dialogs, sheets, panes, empty notes               | `rounded-2xl`               | `--radius-2xl`                |
| Chips, badges, `Segmented`, switches, avatars            | `rounded-full`              |                               |
| Small marks inside a component (code thumb, bar segment) | `rounded-md` / `rounded-sm` | `--radius-md` / `--radius-sm` |
| The checkbox, swatches of a legend, a strip's bracket    | `rounded-xs`                | `--radius-xs`                 |

`rounded-lg` is the radius of what is small and stands in a row or a grid of its kind: a small
button (`sm`), a row of a menu, a picker or a list, a small tile (a colour, a file, a page of the
stream), a day of the calendar; and the surface such rows stand on: a menu, a popover, a tooltip,
the list of a `Select`.

All radii come from `--radius`. `rounded-3xl`, `rounded-4xl` and arbitrary radii are not used, nor
any step without a row above, nor `rounded` without a step (`design-system.test.ts`).

**Borders:** one hairline, `border` in `border-border`. Cards use `border`, not `ring`. Dashed
borders mean "empty" or "add": `EmptyNote` and the dashed "+ …" chip.

**Shadows:** cards have none. Popovers, menus and dialogs use the component's shadow. Marks on a
page image use `.mark-glass`; a pinned page of the viewer uses `shadow-pinned`. Three more: the
chosen option's pill of `Segmented` and the paper
of the viewer's pages and of a page tile (`PageTile`) `shadow-sm`, "Nach oben" (`ToTop`), which floats over the content,
`shadow-lg`. No other shadows; a hover shows a border, not a shadow.

**Dividers:** `ui/separator`, not hand-built `h-px`/`w-px` elements.

## Spacing and layout

- **Page:** `flex flex-col gap-6` from the header down, on every width. The document page is the
  one exception: it keeps `gap-4`.
  Sections inside a page use `gap-3` between their title and content.
- **Card padding:** `Card` sizes only: `row` = `p-4` (an item of a list), `sm` = `p-3.5` (dense
  panels: facts, relations), `md` = `p-5` (default), `lg` = `px-5 py-4`, `sm:px-6` (the sections
  of the system page), `flush` (the card's rows or parts pad themselves). Hand-built paddings
  are not used.
- **Steps:** gaps, paddings, margins and the edges of a square take Tailwind's steps (`gap-4`,
  `mt-5`, `size-8`), no number of pixels in brackets. In brackets stands only what is no step: a
  part of the font size (`em`), a share, something computed (`calc()`, a safe area), the width or
  height of a column, a chart or a pane.
- **List rows:** `Card` with `size="row"`, at least 56 px tall.
- **Breakpoints:** Tailwind defaults: `sm` 640, `md` 768, `lg` 1024, `xl` 1280, `2xl` 1536 px.

### Page frame

`AppShell` holds every signed-in page. Each page starts with `PageHeader`:

- **Back link** (optional, detail pages): `BackLink`, above the title. It leads to the list the
  page came from, with that list's state: lens, filters, search and sort.
- **Title**: `PageTitle`, the `<h1>` in `text-title`, optionally followed by a count or a badge
  (lane). A long word breaks with a hyphen; one that cannot (a file name) breaks anywhere. A
  search counts what its words find: with the meaning, the rest are
  "ähnliche nach Bedeutung", never part of the number ("Treffer: etwa 15, dazu ähnliche nach
  Bedeutung"; nothing for the words: "Keine Treffer für die Wörter, ähnliche nach Bedeutung").
  Where it does not know all its hits (`total_at_least`), the number is a lower bound
  ("Treffer: mindestens 3.500"; "Treffer: mindestens 15, dazu ähnliche nach Bedeutung"). While
  its answer is on its way, no number stands there: that of the list before is not its hits.
- **Subtitle** (optional): one line in `text-sm text-muted-foreground` under the title.
- **Actions**: right of the title, at its height. The primary action of the page is last
  (rightmost). On the phone, a page action may become an icon button. It keeps its label as
  tooltip and `aria-label`.

The header shows **while loading and after an error** (`Loading`, `LoadProblem` below it). The title shows a skeleton or the generic
name of the page ("Regel"), never "Edit " with an empty name.

The tab's title names the same: until the name is loaded its kind ("Regel · Lekto DMS"), never the
list one came from. A screen reader hears the title a navigation ends with; the name that is loaded
later `LateTitle` says, for every page (in the root layout).

### Page widths

| Width    | Max     | Class        | Pages                                       |
| -------- | ------- | ------------ | ------------------------------------------- |
| Wide     | 1600 px | `max-w-wide` | Documents (`/documents`), the document page |
| Standard | 1040 px | `max-w-page` | Every other page, settings included         |

`AppShell` sets the width: a page marks itself `data-wide` (fills the window) or `data-roomy`
(wide, scrolling) to get the wide one.

Content inside a standard page may be narrower for reading (a form column), never the page itself:
its outermost element sets no width.
From desktop width the document page fills the window and scrolls only inside its panes. On the
phone the page scrolls.

## Navigation

- **Menu:** two groups divided by a line. _Work_: Posteingang · Dokumente · Spaces · Regeln ·
  Webhooks. _Administration and operation_: Stammdaten · Nutzer · System, the system at
  the outer right. The rights stay: master data for who may create a kind of it (a role, see
  [Settings](#settings)), users for admins only.
- **From `lg` (1024 px):** the menu stands in the header. Below `xl` (1280 px) the second group
  goes behind "Mehr" (a dropdown), from `xl` it stands in the header too.
- **Below `lg`:** a sheet from the right, 320 px wide. Its button is the rightmost item of the
  header.
- **Start page:** the overview at `/`, reached by the logo; it has no menu entry.
- **Header items:** logo (the owl's head before the wordmark "lekto", see
  [Logo and owl](#logo-and-owl)), menu, search (the field where the header has room,
  `searchPlaces`: from `md` to `lg`, where the menu is behind its button, and from `2xl`, beside a
  menu of more than six areas from 1720 px; otherwise the magnifier), user menu (avatar, round,
  its name as tooltip); while there is no connection, the badge "Offline" beside the logo
  ([App](#app)).
- **User menu:** name and role, the admin switch "Alle Nutzer einbeziehen", language and appearance
  (`LanguageChoices`, `ThemeChoices`: radio groups of the menu; in the phone's sheet each a
  `Segmented`; the appearances listed once, `THEME_OPTIONS` in
  `lib/theme.ts`), settings, API documentation, sign out;
  last, below a line, the version that runs ("Lekto 0.8.0", `text-xs`, muted, no item to
  choose; `lekto_version` of `GET /auth/me`). On the phone (below `sm`) the sheet holds all of
  it, the version at its end: the header shows only logo, magnifier and menu button.
- **Inbox counter:** a badge on the menu entry, coloured by the worst lane it holds.

## Logo and owl

- **Logo** (`Logo`): the owl's head, a tile in the brand colour with feather ears; one eye is the
  magnifier, the other reads (its pupil looks down to the right); a small beak below. The wordmark
  "lekto" in Geist Mono follows it; the head is 1.2 em, so the logo is sized by its font size. In
  the dark theme the tile takes the lighter brand colour and the strokes turn dark. The same
  drawing is `static/favicon.svg` (always petrol and white), the Apple touch icon (on the `panel`
  tint) and the head of the release banners (white,
  the face in the banner's ground).
- **Owl** (`Mascot`): the same face on a body whose belly is the three lines of a page, sitting on
  a line. It stands only where a moment is rare and means something, never as decoration of a
  working view:
  - the sign-in page, at the foot of the panel, 112 px wide (from `lg`; the phone has no panel and
    keeps the small logo);
  - the page that does not exist (404), 80 px, in place of the logo; every other error keeps the
    logo;
  - `EmptyNote` with `mascot`, 64 px: the inbox with nothing waiting (tab "Alle"; its other tabs
    stay plain) and the documents before the first one (not "Kein Dokument passt zu diesen
    Filtern").

  Screen readers skip it. A new place needs a decision
  and its entry in the guard.

## Components

The primitives live in `src/lib/components/ui` (shadcn-svelte on bits-ui, adapted to these
tokens). The app's own components live in `src/lib/components`. Use them as listed here. Before
building something, look in [COMPONENTS.md](COMPONENTS.md) (every component by its use, with its
section here), here and in `/dev/components`. A new component gets its line there.

What cannot be used now (`disabled`, also as `data-disabled`, `has-disabled` and the like) is
greyed with one strength everywhere, half (`opacity-50`): a button, a field, a segment, a chip, a
day of the calendar, a bar of a period. It is greyed once: where a frame
greys what it holds as a whole (a `Choice` with its text, a `ChoiceCard`), the box in it does not
grey again (`disabled:opacity-100` takes its own greying back), never half of half.

### Buttons

`Button` (`ui/button`). Buttons are rectangles with rounded corners (`rounded-xl`), like inputs.
Chips and badges are pills; a pill is never a button that starts an action.

| Variant       | Use                                                               |
| ------------- | ----------------------------------------------------------------- |
| `default`     | The primary action. At most one per view (page, dialog, card)     |
| `outline`     | Secondary actions next to a primary one; actions in a page header |
| `secondary`   | Quiet actions inside cards and panels                             |
| `ghost`       | Toolbar and row actions, "Abbrechen"                              |
| `destructive` | Delete, remove, revoke                                            |
| `link`        | Text actions inside running text ("Alle anzeigen")                |

| Size            | Height | Use                                                                                                    |
| --------------- | ------ | ------------------------------------------------------------------------------------------------------ |
| `default`       | 40 px  | Pages, headers, toolbars, dialog footers                                                               |
| `sm`            | 32 px  | Rows and cards (desktop)                                                                               |
| `sm-phone-icon` | 32 px  | `sm` whose word is for a screen reader on a phone (`max-sm:sr-only`): there its icon alone, 44 px wide |
| `lg`            | 48 px  | The sign-in page only                                                                                  |
| `stack`         | 56 px  | Its icon over its word: the actions of a phone's selection bar of five (the pages of "PDF bearbeiten") |
| `inline`        | text   | A button beside a value, outside running text; at least 24 px high, 44 px each way on a phone          |
| `text`          | text   | A button that reads as a word in a line of running text (`p`)                                          |

Under the pointer a button's ground moves away from its writing: `default` and `secondary` mix a
little of the foreground into it, `destructive` takes twice its share. The writing keeps 4.5:1
there as at rest, on every ground a button stands on (`colors.test.ts`).

On the phone every button is at least 44 px tall (see [Touch targets](#touch-targets)). The
component handles this by its size: `text` has no height, a word in running text (`p`) stays a
word; `inline`, an action beside a value, outside running text ("Ändern" in `document/KeepingCard`),
carries `min-h-6 max-sm:min-h-11 max-sm:min-w-11` (24 px, 44 px on a phone) itself, wherever it
stands, and the layout spec measures it there. A page does not take that back (`min-h-0`,
`min-w-0`, `h-*`), nor put `inline` in a `p`; `design-system.test.ts` refuses both. Pages and components do not give a `Button` or `IconButton` a height of their own
(`h-*`, `size-*`, also through a class constant); a size from the table does it, and
`design-system.test.ts` refuses one. A button in a row of small things (the inbox's "Als gesehen
markieren") is `sm`; one that shows only its icon on a phone ("Als gesehen markieren",
"Wiederherstellen" in the trash and of a deleted user) is `sm-phone-icon`, never `sm` narrowed by
hand.

**Icon buttons:** `IconButton` only. It takes a `label` (its tooltip and `aria-label`), a variant
and a size (`default` 40 px, `sm` 32 px), optionally a shorter `hint` as tooltip. Spread a menu
trigger's props on it to open a menu. Icon buttons are rectangles like every button. There is no
round "+". The account's avatar in the header is no icon button: round as every avatar, its initial
on `primary`, its name as its tooltip. Plain `<button>`s are allowed only for whole-row targets
and chips, never as look-alikes of `Button`.

**Menus:** several actions of one object go into a menu: "…" for the rest, "Herunterladen" for
formats, the sort as `SortMenu`. A menu opens at its trigger, on the phone too:
there it is as wide as the page, 16 px from both edges, with rows of 48 px, `text-base` and
icons of 20 px (`ui/dropdown-menu` draws it so; no menu sizes itself). An open menu has no
focus outline of its own; the row the keyboard is on shows it. A destructive action ("Löschen")
stands last, behind a line (`design-system.test.ts` checks it). A choice from many by
searching is no menu: it is a `PickerShell` (see [Dialogs, sheets, editors](#dialogs-sheets-editors)).

**Pen:** in every list whose entries have an editor, `EditButton` is the last column behind a
divider. Where the editor only shows the entry (`viewing`: the person may not change it) it is an
eye, named "„…“ ansehen".

### Fields

- **`Input`**: `rounded-xl`, 44 px tall, `bg-card`, `border-input`. `Textarea`, `Select`,
  `SearchSelect`, `DateInput` and `SearchField` share its look through `ui/field-look.ts`
  (`FIELD`, `FIELD_HEIGHT`, and `FIELD_FRAME` for a frame around an input).
- **Text size:** what stands in a field is `text-field` (in `FIELD`): 14 px, and 16 px on a phone and
  wherever the pointer is a finger (a phone held sideways, a tablet), since iOS zooms the page into
  a field with smaller text. A field sets no size of its own but a larger one (the codes of the
  sign-in page); the editor of a template takes the same step (`design-system.test.ts`).
- **The Enter key of a phone's keyboard** says what it does there (`enterkeyhint`): "Fertig" in an
  `Input` and in the search of a picker, "Suchen" in a `SearchField`, "Öffnen" at the sign-in; in a
  `ChipInput` it stays the plain one, which adds the next.
- **Label:** `Label`, or `HintLabel` when the field has help (info button beside the label, see
  [Help](#help-and-tooltips)). Every field has a label.
  The info button (`InfoHint`) reaches over the label's line without making it higher: a label
  with help is as high as one without.
- **A line under a field** (`Field.Description`): only a short fact one needs
  while filling it in: a range, a format, what empty means, a limit ("1 bis 64.", "Leer heißt:
  läuft nicht ab."), or the values that go with it ("Für alle Typen: …"). One line, at most 60
  characters of its own text (values aside), always a message. Whatever explains goes into the
  `HintLabel`; a field may have both. `design-system.test.ts` enforces it.
- **A switch row** (`SwitchRow`): the label with its `InfoHint`, under it one short line that says
  what the switch does (a message of at most 60 characters, as the line under a field), the `Switch`
  at the end of the row. Every switch of a setting in a dialog or form is one: "Nur von Hand",
  "Am Dokument zeigen" and "Abgeschlossen" in the tag dialog, "Alle
  Ereignisse" and "Anfragen signieren" of a webhook. `design-system.test.ts` allows a described
  switch only in it, and keeps its line short.
- **Errors:** `Field.Error` under the field, tied to it with `aria-describedby`. A field in error stays
  red while it has the focus (`aria-invalid:border-destructive`; the template editor says the same
  with `focus-within:`).
- **`Select`**: a short, fixed list. On desktop a list in the style of the other pickers, on the
  phone the system's native picker. Options of one `group` follow each other under its heading
  (`optgroup` on the phone): the kinds of facts by their labels, a person's alone below
  (`kindOptions`, the kinds from `GET /fact-kinds` in `fact-kinds.svelte.ts`).
- **`SearchSelect`** (one of many by searching: contact, document type), looking like a `Select`,
  wherever one is chosen: a document, many documents, a mailbox's and a mail rule's type of the mail
  text, a rule's action and the value of its condition; the contact of a user's identifier and the
  other contact an identifier of the facts goes to. A contact is never chosen from a `Select`;
  `design-system.test.ts` enforces it. Without `noneLabel` where a value must be chosen (a rule's
  contact or type). A `PickerShell`: a popover on desktop; on the phone a sheet from the bottom
  named by its `title` ("Kontakt wählen"), with a close button and rows of 48 px; a choice closes
  it. Who may create the kind (admins, a role) can create from the search (`CreateOffer`).
- **`SearchField`**: every search input, in pickers, lists and pages alike; no other `type="search"`.
  The header search and the document search are `SearchField`s inside a form, with their end (the
  key `/` as `ShortcutKeys`, the × that clears) in the snippet `end`. As high as every field
  (`FIELD_HEIGHT`, also in the header, which stays 64 px); `size="sm"` (36 px) only in the narrow
  filter panel. The buttons beside it keep their 40 px and stand centred, as
  beside every field.
- **Dates:** `DateInput` (the bits-ui date picker: day, month and year to type, a calendar
  beside them), in the UI language; its value is the API's day (`2026-10-26`). With
  `granularity="minute"` hour and minute follow, in the UI language too, and its value is the
  local date and time (`2026-10-26T14:30`): when a document came in. Not
  `<input type="date">`, `"datetime-local"` or `"time"`; `design-system.test.ts` keeps them out.
  `PeriodInput` handles periods. **A date typed in part is not "none":** once the field is left
  (not only the window) it says "Das Datum ist nicht vollständig." below itself, so it stands in a
  column, never in a row; and the form saves nothing meanwhile, as with a period it cannot read
  (`onunreadable`).
- **Tags of every kind:** `TagPicker`. One field with the chosen chips and a dashed "+ …" chip. The
  choice opens as a popover on desktop and as a sheet from the bottom on the phone.
- **A topic as a value** (of a document, in a rule's action, on many documents, of an identifier):
  the `TagPicker` with one choice (`single`). Without a topic the dashed
  "+ Thema" chip; with one its chip alone, no "+": the × clears it, its name opens the choice to
  change it. The choice is a flat list of radios, without the topics above a topic; a click chooses
  and closes it (no "Fertig"; the keys only move the choice, Escape closes). The topics a contact
  enables are several: the plain `TagPicker`.
  `design-system.test.ts` keeps the topic out of `Select` and `SearchSelect`.
- **A tag's parent**, of every kind: the `TagPicker` with one choice as well,
  without the offer to create; without a parent the tag stands at the top. It offers the tags of
  its scope but itself, those below it and the closed ones.
- **Free values as chips** (other spellings, other names): `ChipInput`.
- **One height**: every field is 44 px high (`FIELD_HEIGHT`), in a row of
  fields too (a rule's conditions and actions, an identifier opened in its list, a space member's
  role), and a `TagPicker` or `ChipInput` with one line of chips is as high. Only the search of
  the narrow filter panel (`SearchField` with `size="sm"`) and the select of `LensEditor`
  (`h-9`) are 36 px high. `design-system.test.ts` allows no other height on a field, also through
  `class={…}`; a raw `<input>` with a type (the colour well of `ColorPicker`) takes `h-11` by
  hand.

### Checkboxes, radios, switches

- **`Choice` / `ChoiceBox`** (`ui/choice`): every checkbox and radio. A native input
  (`appearance-none`), drawn from the tokens: `border-input`, checked in `primary`.
  `no-raw-choice.test.ts` enforces it.
- **`ChoiceCard`**: one answer of a choice among a few as a card, the radio at its start, what the
  answer is and does beside it (the kind of a new tag, the types a field applies to, where a
  document goes, the contact an identifier of the facts goes to). `rounded-xl`, `p-3`; chosen,
  `border-primary` and `bg-panel`, a border, no ring. A lone radio (`ChoiceBox type="radio"`) stands
  only in it. One that cannot be chosen, by its `disabled` or a disabled fieldset around it (a
  `FilingBox` that cannot be edited), greys whole (see [Components](#components)) and shows neither
  a hand nor a hover.
- **`Switch`**: a setting that stays on or off (a rule active, a webhook active, a field set by
  hand only). Outside a form it takes effect at once; in a dialog or form it takes effect with
  its save and stands as a switch row ("Fields"). A switch is never shown together with a badge
  that says the same thing.
- **Checkbox or switch**: a checkbox for an option of the one action it stands
  at ("Auch alle API-Tokens widerrufen", "Danach das nächste Dokument öffnen", reading again with
  the VLM) and for several values of one choice (the rights of a token, the events of a webhook,
  when a rule runs); a switch for a setting that stays.
- **`ColorPicker`**: its own `radiogroup` of swatches. "Mehr Farben" only shows the browser's picker
  and the field for `#rrggbb`; the colour changes with what is picked or typed there. **`IconPicker`**:
  the Lucide picker.

### Chips

`Chip` is the one chip: a pill, `md` 32 px (`h-8`) or `sm` 24 px, icon and name, optionally
removable (`onremove`, a ✕ with a hit area of 44 px on the phone; it reaches over the end of a name that is only text, never over a name that is a target itself; its round hover stays inside the pill, clear of its edge: 24 px in `md`, 16 px in `sm` with 3 px all round; the ✕ is `ChipRemove`, the same in `TagChip`) or toggleable (`pressed`:
`aria-pressed`; on, the selected look and a bolder name, no check, at the width it has off
("Steady layout"); only where each toggles on its own, see "Tabs and switches"), or a link (`href`):
in the look of a toggle, `current` the one shown (`aria-current="page"`, selected and bolder), the
lenses on a phone. Its variants:

| Variant    | Use                                                                                                      |
| ---------- | -------------------------------------------------------------------------------------------------------- |
| `neutral`  | Free values (spellings), search words; a type a field is required in                                     |
| `outline`  | Groups (contact and type groups), quiet values; a type a field is optional in                            |
| `selected` | What is chosen: active filters, a toggle that is on (`bg-panel`, text `brand`, a 1 px edge `primary/45`) |
| `add`      | The dashed "+ Gruppe" / "+ Thema" / "+ Name" that opens a picker                                         |

Tags and topics in their colours (`chipLook()`) are `TagChip`, drawn in the same shape; a closed tag
(see [Closed tags](#closed-tags)) is a `TagChip` with `closed`, without its colour. The colours of the tags
belong to the tags: a mark of another kind is a `Badge`. The one exception: the tile of a field's
data type takes one fixed colour of the palette per data type (`field-type-look.ts`, see
[Master data tabs](#master-data-tabs)). What a signal said about a value
(`CandidateSources`, the options of `FilingBox`) is a `Chip size="sm"`: `selected` where it counts,
`neutral` where the signal was not sure. A say with more than one measure is a
chip per measure ("Sprachmodell", "Name passt 92 % (ab 85 %)"; "2 von 3 ähnlichen Dokumenten",
"Ähnlichkeit bis 0,73"), never one joined by "·". A count that is no state (the facts
of a document) is a text link, not a pill in a lane's tone. All chips
are pills, topics included. The field a chip stands in names its kind. `TagChips`, `GroupChips`,
`FacetChips` and `ChipInput` render `Chip` or `TagChip`; a chip of a contact carries its
`ContactAvatar` (`xs`) in the place of the icon (the filter bar). A chosen value of the filters is
one `ChosenFilterChip`, in the rows of the filter bar and above the list alike. A filter's value (`FacetChips`) is a toggle (`pressed`):
a plain one a `Chip`, a tag, topic or group a `TagChip` in its colour, chosen with a 2 px ring of
`primary` at its edge and 2 px of the card inside it, nothing beyond the pill, and a bolder name;
24 px (`sm`) on a desktop,
32 px (`md`) with a finger's 44 px on a phone, the rows `gap-y-3` apart. One
that holds no documents in the choice stays where it stands, greyed and not to choose
(`disabled`; "Steady layout").
A value the filters leave out (`Chip` `mark="not"`, `TagChip` `excluded`) keeps its look, a tag
its colour, with ⊘ before it in the warning colour and a dashed edge (`destructive/60`); a screen
reader hears "nicht", and a toggle says `aria-pressed="mixed"`. "Ohne Kontakt" (`mark="none"`) is
the same pill without a value. A condition of the filters is `outline`, with the icon of what it
looks at (a field's by its data type, `field-type-look.ts`; a fact, a relation, the channel, the
mail, the folder, a lens).

### Stepper

`Stepper` steps back and forth through a row of things and says where one stands: "Dokument 2
von 31" through the documents of the Beam, of the inbox and of the document list, "Fundstelle 2
von 5" through the places of the Beam, "Serie" through a document's series below its relations
(the series bar: the one before and after it in the Beam; the newest says when the next is due). The two arrows (`IconButton`,
`outline`, `sm`) stand together at the edge the stepper stands at, the text (`text-sm`, muted,
tabular figures) on the other side: `side="start"` "‹ › Text" where it starts a row (the Beam),
`side="end"` "Text ‹ ›" where it ends one (the head of a document). At the first and the last the
arrow is disabled, never gone. A step is a link (a document of the inbox or the list) or an action
(the Beam, also on ← →). A list's pages are `Pagination`, a calendar's months `DateInput`'s own; any
other pair of arrows is a `Stepper`.

### Page stack

"PDF bearbeiten" (`PageEditor`) shows a document's pages as a stack to edit:
choose, turn, remove, reorder, cut into parts, and add the pages of a file from the device or
of another document. Its tools stand fixed under the title (`EditorShell` `top`), only the stack
scrolls: the parts as `Badge` `muted` in a `SidewaysRow` ("Teil 2 · S. 3–4"), "Hinzufügen"
(`outline`, a menu: "Datei vom Gerät …", "Dokument aus Lekto …"), "Rückgängig" and
"Wiederholen" (`IconButton`), all `sm` on a desktop; below them the selection bar. On a phone the
tools are `default`, the parts a row of their own after the number of pages, and the selection bar
stands fixed under the stack (`EditorShell` `bottom`); while nothing is chosen a line there says how
to choose, move and cut. The description under the title says "12 Seiten · 3 Teile"; the footer
starts with how the keyboard works it (`footNote`). In a low window the tools stay a desktop's, and
the number of pages stands before the parts, for there is no description.

- **Page tile** (`PageTile`): the paper of a page (its image with `shadow-sm`) in a square, turned
  as it will be, its place below ("Seite 3", `text-meta`) as a `BeamTitle` that shows it in the
  Beam among the parts (out of the tab order; B on a page does the same), a `ChoiceBox` at the
  top left.
  The tile is the label of its box: a click or a tap anywhere chooses it, with Shift up to here;
  chosen, it has the chosen look of "Choosing many" (`bg-panel`, `border-primary`). The tiles are
  a grid with one tab stop (the boxes, `grid-keys.ts`, as the icon picker): the arrows, Home and
  End move the focus, Space chooses, Ctrl + arrow moves the page, Enter cuts after it. A mouse
  moves a page by dragging it (the chosen ones together where it is chosen); a finger rests on
  it first (400 ms), then drags; resting without moving chooses it. Held near the top or the
  bottom of the stack (64 px), the pages scroll on, so that one reaches every place in one go.
- **Page cut** (`PageCut`): the gap between two tiles is a toggle "Nach Seite n trennen"
  (`aria-pressed`), 24 px wide, 44 px on a phone. Set, a line in `primary` with the scissors on a
  `primary` circle; unset, the scissors faint (`muted-foreground` at half strength). A page being
  dragged shows where it lands as the line of that gap. It is no tab stop: the keyboard cuts with
  Enter on a page; the footer says how.
- **Choosing** uses `SelectionBar` (`inDialog`), always there on a desktop, as the documents
  list's: "Auswählen" (`SelectionChooser`: "Alle Seiten auswählen", "Keine
  auswählen"), "n Seiten gewählt" ("Keine Seite gewählt"), then the tools "Nach links drehen",
  "Nach rechts drehen" (an `IconButton` each), "Verschieben", "Löschen", "Abtrennen" (`outline`,
  `sm`, each with its icon, disabled while none is chosen), on one line; nothing comes or goes as
  the choice changes. "Verschieben" is a menu: "Nach vorn" and "Nach hinten" by one place
  (disabled at the front, at the end), "An eine Stelle …" a `FormDialog` (`sm`) with a `Select`
  "Neuer Platz": "Am Anfang", "Nach Seite n". Whatever is dragged has such a way without
  dragging. On the phone "Auswählen" follows the count and the tools share the width (`stack`:
  icon over word, the first two "Links" and "Rechts"), each as much as its word asks.
- **The parts**, the second step: a `Card` (`row`) per part whose head is the button that shows it
  in the Beam, as a card of a list is: its first pages as a small stack, "Teil n" and below it its
  pages (muted), the eye at its end in a round `bg-panel` mark, and a `Segmented` (`sm`) "Neue
  Fassung | Neues Dokument" at its end (on a phone below, `equal`, the full width); at most one part
  replaces the document (choosing it lets go of another). The step says nothing more of what
  follows: the question does.
- **The question before applying**: "Übernehmen" asks first, in the window a
  document's form asks with before saving (`ChangeDialog`, "Was die Änderung bewirkt", see
  "Change preview" under [Lists](#lists)), described "Noch ist nichts gespeichert. Erst „Übernehmen“
  führt die Änderung aus.". Its `DetailList` has a row per part, "Teil n · S. x–y", with what it
  becomes: "Fassung 3 von „…“" (the number once the versions are known), "Was Du dort
  entschieden hast, bleibt." muted below, or "Neues Dokument"; then "Entfernt" with how many
  pages of the documents are in no part, "Die Seiten bleiben in der vorigen Fassung." muted below
  where one replaces; then "In den Papierkorb" with the titles that go there in `destructive`,
  struck through (as a removed tag), what follows muted below. After a line, muted, that every
  result runs anew and waits in the inbox. Its "Übernehmen" is
  `destructive` where no part replaces the document, else `default`.
  Nothing is stored before it is agreed to; an error stays in it.
- **Merging**: with the pages of other
  documents, the dialog merges them and says so ("2 Dokumente zusammenführen", on a phone
  "Zusammenführen"). Each document has a letter, A the one edited, B, C, … in the order they
  joined: a tile carries its document's letter as a `Badge` `outline` at its top right (not a
  colour), its box is named "Seite 3, aus „…“", and a `SidewaysRow` under the tools names them
  ("Seiten aus" A · …, B · …). Another document joins through "Dokument aus Lekto …": a
  `FormDialog` (`md`) "Dokument aus Lekto wählen" with a `SearchField` and the documents as radio
  `Choice` rows (title; date, pages), the newest first, a search over all words while one types;
  a document that cannot join stands disabled with why in its row (on the stack already, a mail,
  being processed, not the user's to edit, without page images); "Seiten hinzufügen" puts its
  pages after the chosen ones. In the second step a `Select` "Neue Fassung von" over the parts
  names the document the part that replaces makes the next version of (it keeps its data); the
  question says which documents go to the trash and that their versions stay with it. A merge
  needs that part: without one "Übernehmen" is disabled and an `Alert` `note` below the parts says
  so ("Mach einen Teil zur neuen Fassung. Zu ihr kommen die Fassungen aller Dokumente.").
- **From the list**: "Zusammenführen …" under "Mehr" of the selection bar of the documents list
  opens the dialog with the pages of every chosen document, in the order they were chosen, the
  first the one edited. Where they cannot be merged (fewer than two, every hit rather than single
  ones, a chosen one a mail, processed, or not the user's to edit), the entry is disabled with
  why under it.

### Badges

`Badge` (`ui/badge`) shows a state or a short fact. It is never a button. The one exception:
"Titelmuster von …" at a rule (`TitlePatternBadge`) opens the dialog of its
type for an admin, with a hit area of 44 px on a phone. Its tones come from `tones.ts`, shared
with every lane mark:

| Tone                                | Use                                                                                        |
| ----------------------------------- | ------------------------------------------------------------------------------------------ |
| `green`, `yellow`, `red`, `running` | Lane and state ("Erledigt", "Prüfen", "Eingreifen", "In Verarbeitung"; "Aktiv"); with icon |
| `yellow` without icon               | A caveat that matters: "Unsigniert"                                                        |
| `green`, `muted` without icon       | A recommendation ("Übernehmen empfohlen" `green`, "Verwerfen empfohlen" `muted`)           |
| `note`                              | Neutral information with meaning ("Persönlich", scope, kind); with `Clock` "vorgeschlagen" |
| `red` without icon                  | A proposal rejected: "verworfen"                                                           |
| `primary`, `note`, `muted`          | The source of a setting: Umgebung (it wins), Datei, Standard                               |
| `muted`                             | Plain facts ("+3", counts, "Pausiert", "Deaktiviert", "Gelöscht", read only)               |
| `primary`                           | What is marked as chosen: the current version, a suggestion                                |
| `outline`                           | A person or an owner; the space of a foreign document                                      |
| `default`                           | The solid accent; not used on pages so far                                                 |

Sizes: `sm` 20 px (in rows, `text-xs`, the default), `md` 24 px (in headers), `lg` 28 px (the
lane of a document in its row or head). `LaneBadge` is `Badge` with the lane tone. Hand-built
pills are not used. A row of badges that has to stay one line (the parts of "PDF bearbeiten") is
`SidewaysRow`: wider than the room, it scrolls sideways with a fade at the cut edge, as the
`TabBar` does, and never widens the page.

`VolumeMeter` shows how loud something is as three rising bars (`muted-foreground` on `border`),
always beside a text that says it in words (`aria-hidden`): how often a webhook event comes for
one document ("1×", "2–7×", "≈ 13× je Verarbeitung"), with a line under the list that adds up
the chosen events.

`Meter` shows a share as a bar (`primary` on `muted`), its percentage beside or above it: how much
of the documents the index holds, how often a signal was right. How far something is (the next
training of the classifier) is a `Progress`.

### Tabs and switches

Two components that **look different on purpose**:

- **`TabBar`**: the tabs of a page (inbox lanes, document, master data, system, settings). Links that change
  the URL. **Underline tabs:** text in `muted-foreground`, the current tab in `foreground` with a
  2 px `brand` underline. A bottom border runs across the bar. It scrolls sideways on the phone
  with a fade at the cut edge, the current tab in view (again when the fonts have loaded and
  widened the row; only the bar scrolls). Counts and dots sit beside the label; a dot is `AlertDot` (8 px,
  red or yellow), always with its words for a screen reader. The tab chosen keeps the focus, and the
  page its place ([Focus](#focus)).
- **`Segmented`**: a choice of how to show something (pages, grid/list/stream, text/pages,
  form/facts, the period of the automation, which decisions the system page counts ("Entschieden"),
  language and appearance in the phone's sheet, the grouping of a lens; the
  parts of a long dialog under its title: a contact's, an account's), which
  part of a list shows (the open identifiers by source, the identifiers at contacts by source, the tags by kind, the proposals by kind, the jobs by state, the
  deliveries by outcome; with counts), and in a form a choice among two or
  three short options that changes what follows (a webhook's trigger and body; the date of a
  rule: on the day, before or after, its unit, the end of which period). A grey bar with
  the choice on a light pill that slides over (`motion-safe`, not on first show). Sizes: `md`
  40 px, `sm` 32 px; 44 px on the phone. With icons only (`names="hidden"`) every option has a label for its tooltip.
  Where it is wider than the room (a phone, five options with counts), it scrolls sideways as the
  `TabBar` does, the chosen option in view and a fade at the cut edge; it never widens the page.
  An option that cannot be chosen now is disabled (`disabled`, at half
  strength); a text near the bar says why, not only a tooltip.

**Which one**: one of a few with always one chosen, whether it picks a view
or narrows a list, is `Segmented`, with counts where the list knows them. A `Chip` with
`pressed` is only for choices that each toggle on their own, several at once or none: the
channels of the automation, the quick picks of a period (a second tap lets go), the sections of
the tab Konfiguration. No other tab or
segmented look exists.

### Cards

`Card` (`ui/card`): `rounded-2xl border bg-card`, sizes `row`, `sm`, `md`, `lg`, `flush` (see
[Spacing](#spacing-and-layout)); `as` picks the element (`li`, `section`, `article`, `form` …),
`cardVariants` draws the look on an element that cannot be a `Card`. `tone="open"` puts a card on
the yellow of its lane: what waits for an answer of the person (the open filing question, a
field to check), and nothing else. Where cards stand in a card (the rule editor: groups of
conditions, their rows, the actions), all are `sm`: a card inside one of its kind is
`tone="nested"` (`bg-secondary/40`), a row inside a card `tone="inset"` (the page's ground). `Card.Title` renders a heading (`<h2>` by default, `level` to
change it) in `text-md`. `Card.Description` is `text-sm text-muted-foreground`. `Card.Header`
(title, description, action) brings the gap to what follows it (`mb-3`); neither the card nor what
follows adds one.

A box around content is a `Card`, `StatTile`, `CodeBlock` or `Alert`, never border and radius by
hand. No card, so with a look of their own, are:

- a control and what looks like one: a field, an answer to choose, a tile to press, a value to copy
- what floats: a popover, a menu, a tooltip
- a dashed outline, which holds the place of what is missing
- the panel of a processing step, which takes the ground and the edge of the step's tone
- a row of a list that takes ground and edge when it is the chosen one
- the frame of a picture: a page, a QR code, a chosen icon

`StatTile` is the one tile of a figure with its word below (the tabs of the system page): a
`Card` of size `sm` with the figure (`text-figure`; `kind="value"` for a smaller value with its
unit in `text-lg`, `kind="code"` for a technical name), the word in `text-meta` and an optional
hint. `tone="quiet"` puts it on the surface (a tile inside a card, a figure of what is over); a
lane's tone (`green`, `yellow`, `red`) says how the figure stands, with ground, text and edge
from `tones.ts`. A tab of the system page draws no box of its own.

### Code blocks

Text as a machine reads or writes it (a prompt, a file, a template, a secret) stands in
`CodeBlock`: `font-mono text-meta` in a box on the surface, wrapped, never cut. A block that scrolls
gets its height by `class` and a `label`: it is then a region of that name, which the keyboard
reaches. `secret` is a value to take over by hand: a click selects all of it. No other `<pre>` is
drawn but the text of a document, which fills its own pane. A name or a key within a
sentence is `font-mono` alone, without a box.

### Lists

Lists of items (rules, webhooks, spaces, users, master data, mailboxes) are rows in one card, or
cards in a column. Each row has:

1. **Leading** (optional): avatar, icon or thumbnail.
2. **Title**: a link to the detail page, or the opener of the editor where there is no detail page.
   It takes the whole row, and the controls of the row stand above it. A card in a column is
   `ListRow`, which does both.
3. **Secondary line**: `text-sm text-muted-foreground`, with badges at the title. The contacts
   and the types of the master data put their groups and what else they hold in columns of their
   own on a desktop (`MasterRow` with `columns`, see
   [Master data tabs](#master-data-tabs)).
4. **Trailing**: at most the `Switch` (where there is one) and the `EditButton`. Counts may stand
   before them as links. A space's row keeps its members and "Verlassen" as icon buttons. A
   control of a row waits for its own answer alone, and no list asked for before turns a switch
   back (`lib/switch-list.svelte.ts`).

**Delete, test, rotate secret, log and other actions live on the detail page or in the editor,**
not in the row.

**The deleted users** fold away below the others (`FoldedGroup`, "Gelöscht · 2", the last deleted
first): the one folded group below a column of cards, not at the end of a card, so without its
line (`border-t-0`), the cards inside indented as its rows are. A deleted user has no editor: their
card stands in `bg-surface` (by class; no tone of `Card` is for it) with the name without
"(gelöscht)" and the badge "Gelöscht" (`muted`, a state as "Deaktiviert"), below it username ·
role · "Gelöscht am …" (wrapping, not cut), and "Wiederherstellen" (`outline`, `sm-phone-icon`,
`RotateCcw`; on a phone the icon alone, as in the trash) as the one action of the row; a
`ConfirmDialog` says what comes back. Restored, the user stands among the others and their name
takes the focus (`returnTo`).

**Putting in order** (`OrderList`: the lenses, a lens's card fields): rows in one card
(`inset`, 40 px, 44 px on a phone), each with `GripVertical`, the name, what the place adds,
and "nach oben" and "nach unten" (`ArrowUp`, `ArrowDown`, `sm`; disabled at the ends). A mouse
moves a row by dragging it; the keyboard and a finger take the arrows.

**Choosing many** (the open identifiers): a list whose items are decided many at once puts a
`ChoiceBox` at the start of each row and one in its head that chooses the page. **The chosen look**,
in one place: a chosen row of a table, or of a list inside a card (rows without a border of their
own, `divide-y`: the open identifiers and the trash on a phone), is `bg-panel`; a chosen card or
row with a border of its own (a card of the documents, `DocumentRow`, `PageTile`) is `bg-panel`
with `border-primary` (a border, no ring). While something is chosen, the **selection bar**
(`SelectionBar`) names how many and what an action will leave out, then "Auswahl aufheben" (`ghost`)
and the actions (`outline`, the primary `default` last), all `sm`. The actions are tools: each has
its icon before its word, on a phone above it. Where a menu chooses many at once, "Auswählen"
(`SelectionChooser`: `ListChecks`, a menu) stands before the count, on a phone after it. Nothing in
the bar comes or goes as the choice changes ("Steady layout"): what cannot act yet is disabled. It
has the card look through `cardVariants`: on desktop it stands above the list in `bg-panel` and
sticks below the header (`top-20`, `z-30`: above the band and the group titles of a sticky head,
"Sticky heads"); on the phone it sticks to the bottom of the screen (`bg-card`, a line above), the
hint as a line of its own and its two actions sharing the width. In a dialog (`inDialog`) it stands
in a fixed part of the dialog that does not scroll: above the body, on a phone below it. One item is
still decided in its dialog, opened from its title: the actions stay out of the row. The open
identifiers are a `ui/table` on a desktop; on a phone they are rows built as the rows of the master
data (`MasterRow`): the value as the title with the badge of its source, below it kind · contact,
the number of documents bare and a chevron at the end. The whole row opens the identifier or, while
some are chosen, chooses it. Another source, another kind or other words let go of what is chosen, so
that no action reaches what the list shows no more; another page keeps it.

The documents list chooses in a **selection mode**: outside it the cards and
rows carry no box and no bar shows. A button with `ListChecks` (`outline`, "Auswählen",
`aria-pressed`) beside the sort turns it on and off; on the phone it stands in the row of
filters. In the mode a card or row is the label of its box instead of a link: the box starts
the card's head (the first page stays clear) or the row, a tap anywhere chooses it, and a
chosen one has the chosen look above. The bar (`SelectionBar`) shows from the start of the
mode, with no hit too: an X that ends it, "Auswählen" (`SelectionChooser`: "Diese Seite
auswählen", "Alle N Treffer auswählen" where there are more than the page, "Keine auswählen",
and after a separator "Auswahlmodus beenden"), how many are chosen, a hint while none is, and
the actions, disabled while none is chosen: "Tags" (`Tag`), "Kontakt" (`Users`), "Typ"
(`Shapes`) and "Mehr" (`Ellipsis`, a menu: Thema, Feld, Wiedervorlegen, Ausblenden, Einblenden,
Space, Zusammenführen, Bestätigen, Neu verarbeiten, and after a separator In den Papierkorb in
`destructive`). In den Papierkorb, Ausblenden and Einblenden go at once for documents chosen one
by one and ask first, with the count, for "Alle N Treffer". "Feld
setzen" (`BulkFieldDialog`) takes a field (`SearchSelect`, its data type as the chosen one's
`FieldTypeTile`) and its value in the input the document's form has for its data type; left
empty, the button says "Wert entfernen". Where the page knows the types of the chosen
documents (those it has shown; of all hits, the type facet of their filter, but not while words
search), each field's second line says "Betrag · passt zu 2 von 3", those for all first, a
`warning` alert names how many are skipped and the button "Für 2 setzen". On the
phone the bar sits at the bottom: X, the count and "Auswählen" above, the hint as a line of its
own, the four actions sharing the width below. With all hits chosen the choice is the search
and filters, not ids, and the bar says so (with words, how far the search reaches). A search that
does not know all its hits ("Treffer: mindestens …") offers no "Alle N Treffer auswählen", and the
hint says why. Each action
but "Bestätigen" opens a `FormDialog` (deleting: a `ConfirmDialog` naming the count). The
action runs in the background, owned by the page (`BulkRun`), not by the bar: the bar holds its
actions from the click on (`busy`), then shows a
`Progress` with "412 von 1.234 …" in their place; at the end a toast says what it did,
and where documents were skipped, "Details" opens them with their reasons: in the toast, and in the
bar (the result and "Details" as a text button in its hint) until the next action starts. The
app's frame holds that dialog (`lib/skipped-dialog.svelte.ts`), so that the toast
opens it on every page; it names the documents by the titles the list showed, and asks for the
others. What the
action took is let go of when it ends; what was chosen while it ran stays. The mode
stays after an action and when the filters change (the choice is let go) until the person ends it.

**A rule's dry run** (`/rules/{id}/apply`): what the rule's current version would
change on existing documents, reached by "Probelauf" (`Play`, `outline`) on the rule's page and
after saving a rule. The head carries the rule's `Switch` for who may change it. The documents
stand in groups by what the rule changes: those it
changes in the same fields share a card. Its head (`bg-muted/50`, a line below while open) holds a
box that chooses the group, the changes alike on all of them said once (`RuleEffectChange`: the
field, the old value struck through where it is the same on all, an arrow, the new value; a topic
or tags as their chips, tags as "+" and "−"), how many documents, and an `IconButton` that folds
the group ("Zuklappen", `ChevronDown`). Below, one row per document: its box, the picture of its
first page (`DocumentThumb`, 36 × 48 px), the title (`BeamTitle`), contact, type and date
(`NamesLine`), and only what differs from the head (a title the rule writes from a template, its
notes, the chain); a chosen row is `bg-panel`. Groups stand in the order their first document
came. Documents with a conflict come last, in their own card: `TriangleAlert`
(`lane-yellow-foreground`) in place of the box, the head in `lane-yellow/40` with the badge
"Konflikt" and the conflict where it reads the same on all, a border of
`lane-yellow-foreground/35`, and in each row its own "Regelwert trotzdem übernehmen", never
chosen at first. The dry run loads page after page by itself; the bar stands from its start. The bar
(`RuleApplyBar` on `SelectionBar`) holds a box that chooses every document without a conflict, how
many are chosen, how far it has come (before the first page "Probelauf beginnt …", then "Probelauf
läuft: 1.200 von 2.300 geprüft, 6 betroffen", out of the documents the rule's conditions leave,
"Anhalten" in `ghost`; stopped: "Weiter laden"; at the end the count and those with a conflict), and
"Anwenden" (`default`), or, while the rule is paused and the reader may switch it on, "Anwenden"
(`outline`) and "Aktivieren und anwenden" (`default`), held while the dry run loads. One application
takes at most as many documents as the server allows (`max_documents` of the preview): no more are
chosen by themselves, the box "all" chooses as many, and with more hits the bar says "Eine Anwendung
nimmt höchstens 1.000 Dokumente: Wende die übrigen danach in einem weiteren Lauf an."; with more
chosen by hand it says so in `destructive` and holds both buttons. "Aktivieren und anwenden"
switches the rule on only once applying is taken. Once applied, the bar follows the application in
place of all that, and the list stays pale and inert: waiting for the worker with a turning
`LoaderCircle`, what comes before it (the pipeline's jobs and the other applications, from `GET
/jobs/summary`) and "Jobs ansehen", or the yellow mark of the page "System" with "Kein Worker nimmt
Jobs"; running, a `Progress` with "25 von 46 …"; at the end what it did, "Details" where documents
were skipped, and "Zur Regel", with a toast. The link carries the application (`?application=`):
coming back shows its progress, not a new dry run.

**A run's progress has one place:** a `Progress` stands only in the selection bar of a run on many
(`DocumentsBulkBar`, `InboxBulkBar`, `RuleApplyBar`) and in the summary of an upload (and, no run,
for how far the next training of the classifier is); a page does not draw a run's
progress of its own.

**Pages**: the documents list pages as a table does, in its grid and its list,
with `Pagination` and the page in the link (`?page=`); it offers 25, 50 and 100 to a page (50
at first), remembered as a table's size is. A reconnect of the event stream loads the page
shown again as it stands; only another list (other words, filters, sort or scope) starts at its
first page, and "back" leads to the page one left, in the sort it had. An action of the page and
the event that comes with it load the list and its numbers once (`coalesced`), not each for
itself; until then a row stays that is about to go, its button `busy` (a document restored from
the trash). The inbox and the trash, which grow with "Mehr laden" (`LoadMore`), load every page
they show again so: the place and the choice stay. A page that does not load leaves the rows there
are and says so, a table above them, a list that grows in place of "Mehr laden"; "Erneut
versuchen" asks for that page again, not for the first.

**A recommendation** (the open identifiers): where the data tell what to do with
an item, its row says so in a column of its own as a `Badge` without an icon,
`green` for "Übernehmen empfohlen", `muted` for "Verwerfen empfohlen", "–" where nothing is
recommended (said in words to a screen reader); why stands in its tooltip (its trigger takes
the focus), for a screen reader inside the badge, and in the item's dialog beside the badge. A
value of the `Segmented` above the list ("Empfohlen", with its count) shows the recommended
alone. Taking every recommendation at once is an `outline` button beside the filters with the
count ("Empfohlene übernehmen (9)"), over all pages, after a `ConfirmDialog` that names the
count and why; only for taking over (confirming), never for rejecting.

**A folded group** (`FoldedGroup`; the numbers of third parties among the facts): rows that belong
to a card but rarely matter fold away at its end. Above them a line (`border-t`), then one `button`
the width of the card, at least 44 px: a `ChevronRight` (`muted-foreground`) turned down when open
(`motion-safe`), the count in words (`text-sm font-medium`) and below it what they are (`text-xs
text-muted-foreground`); `aria-expanded` and `aria-controls`. Closed at first; opened, it stays open
while the page shows the same thing. The rows inside look as elsewhere in the card, indented to the
text of the button (`pl-6`). In a filter's dialog the values without documents in the choice fold
away so ("3 weitere Kontakte", "ohne Dokumente in dieser Auswahl"); a search finds them unfolded.
The deleted users fold so below the list of users, without the line ("The deleted users").

**The first ones of a long group** (the facts): a group of rows in a card that
can grow to hundreds (the identifiers and numbers of a long bank statement) shows its first 20.
Below them a `Button` (`variant="link"`, `size="inline"`, `text-meta`, at least 44 px high on a
phone) names how many more there are and shows them ("25 weitere zeigen"), then hides them again
("Weniger zeigen"), as the custom fields of the automation do. Each document starts with the
first 20.

**Grouped by contact** (`IdentifiersEditor` with `contacts`: the identifiers at contacts): where the
rows of a list belong to different contacts, one line per contact, a `button` at least 56 px tall: a
`ChevronRight` (`muted-foreground`) turned down when open, the `ContactAvatar`, the name (`text-sm
font-medium`) and below it the kinds it holds (`text-xs text-muted-foreground`), the count at the
right (`text-meta`, `tabular-nums`). Closed at first; a search opens every group it finds something
in, and the open line keeps its group open. The rows inside look as elsewhere, indented to the name;
one without a contact stands first, its avatar a dashed circle. Where all rows belong to one contact
(the contact dialog), they stay grouped by kind. Above them the source (`Segmented`), then search,
help and adding as one group that wraps as a whole under it where the row is narrow (a dialog),
never the button alone.

**Detail list** (`DetailList`): a few facts of one thing, each a label and a
value, where a table would be too much: the origin of a mail (`OriginCard`), what a file says of
itself (`DocumentFiles`). A `<dl>` as a grid: the labels in a column of 7.5 rem,
`text-muted-foreground`, the values beside them breaking where they must,
`text-sm`, `gap-x-3 gap-y-1.5`. A fact without a value is left out, not shown empty. The card
around it gives the padding (`px-1 pb-1` in a `sm` card, `px-4 pb-4` otherwise). A value is text, or a snippet where
it shows more than words (chips, a value before and after).

**Change preview** (`ChangePreview`): what saving a document's form would do,
in the dialog "Was die Änderung bewirkt" before "Speichern". The dialog is `ChangeDialog` (`md`,
centred on a phone too, the footer's actions there one above the other): its title, a
description that nothing is stored yet, the body scrolling, "Abbrechen" and the action
(`destructive` where something is lost); "PDF bearbeiten" asks with it as well (see
[Page stack](#page-stack)). No other dialog says "Was die Änderung bewirkt"
(`design-system.test.ts`). Each changed field as a row
of a `DetailList`: its value before (muted, struck through; "Nicht gesetzt" when it had none),
an arrow, its value after; tags as `TagChip`s with `change`: a
removed one in red and struck through, an added one in green. Then the rules that run ("Regel, die ausgeführt wird", "Regeln, die ausgeführt werden"),
each in a `sm` card. Who sees the document then, by its lane before and after (the editors
always, the readers once it is green): while that stays as it was, one muted line
("Sichtbar bleibt es für Jane Doe."); when it changes, "Wer es danach sieht" with the space
before and after and the people, a new one with `Badge` `note` "neu", one who no longer sees it
struck through with `Badge` `muted` "sieht es nicht mehr". Where the rules file it out of the
person's own reach, the API shows no value of it: an `Alert` `warning` says so first, and one row
"Geändert" names the fields.

### Tables

`ui/table` only. The head is `text-xs font-medium text-muted-foreground`. Numbers align right with
`tabular-nums`. A count of mistakes is `text-lane-red-foreground` above nought, `muted` at nought;
a count of what went right may name its whole (`29 von 29`, the whole in `muted`) and has no
colour of its own. On the phone a table keeps to the columns that fit;
where it is wider, it scrolls inside its card, never the page, in a region with the table's
name (`label` of `Table.Root`) that the keyboard reaches. A list a person reads item by
item is a list of rows, not a table. Pagination is `Pagination`, 50 to a page unless the table
offers other sizes in a small menu beside the count (`outline`, `sm`): the jobs and the
deliveries of a webhook, the mails of a mailbox and the lists of the master data 25, 50 and 100, 25 at first; the choice is remembered per table in the
browser (`page-size.ts`) and holds wherever that table shows. Above such a table, a `Segmented`
with counts picks what it shows and a `Select` narrows it to a kind (the jobs by state and kind,
the deliveries by outcome and event, the mails of a mailbox by outcome and rule). The documents
list pages the same way (see [Lists](#lists)).

### Dialogs, sheets, editors

| Need                                                                                             | Component                                                                              | Desktop                          | Phone                                                                                                                                                                                        |
| ------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------- | -------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Ask before a destructive action                                                                  | `ConfirmDialog` (alert dialog)                                                         | `size="md"`                      | centred with gutter                                                                                                                                                                          |
| A short form (space, token, code, move, reprocess, new user)                                     | `FormDialog`                                                                           | `size` `sm`/`md`/`lg`            | full screen with the editor bar                                                                                                                                                              |
| An editor of master data, lenses, a mailbox                                                      | `EditorShell`                                                                          | dialog with sticky head and foot | full screen with the editor bar                                                                                                                                                              |
| A secret shown once                                                                              | `SecretDialog`                                                                         | `size="md"`                      | centred with gutter                                                                                                                                                                          |
| A choice from many (tags, facets, topic; contact, type; a document to relate, a field to assign) | `TagPickerDialog`, `PickerShell` (`SearchSelect`, `ReferencePicker`, `AssignmentList`) | dialog or popover                | sheet from the bottom (`PhoneSheet`; `SearchSelect`: see [Fields](#fields))                                                                                                                  |
| Filters                                                                                          | `FilterPanel` ([Filter bar](#filter-bar)); every value of a kind `FilterDialog`        | sidebar; the dialog `size="lg"`  | sheet from the bottom (`PhoneSheet`, 85 % high whatever it shows), title and close fixed on top, "Zurücksetzen" and "Ergebnisse anzeigen (N)" fixed at the bottom; the dialog a `PhoneSheet` |
| A document's pages without leaving the place                                                     | `Beam`                                                                                 | sheet from the right, 640 px     | full screen                                                                                                                                                                                  |

- **Place:** from `sm` on every dialog stands in the middle across, its top fixed at
  `--dialog-top` (`app.css`: 9rem, 16 % of a window lower than 900 px, 8 px in a low one), below
  the header and a toast above it; it grows downward only, to 1rem above the window's edge
  (`--dialog-max-height`). What changes inside (a choice, a search, a fold, what loads) moves
  only its foot. `ui/dialog` and `ui/alert-dialog` place it; no dialog sets a place or a height
  of its own beyond that: a fixed height stops there, `min(…, var(--dialog-max-height))`
  (`TALL`, `fixed`, the tag picker; `design-system.test.ts`). On a phone a dialog is full
  screen, a sheet or, a small one, centred with a gutter.
- **Scrolling:** a dialog's body scrolls in an area as wide as the dialog, with its own padding,
  so the scrollbar stands at the dialog's edge, never over a field; title, parts and footer stay
  (`FormDialog`, `EditorShell`). A dialog with parts keeps one height (`TALL`).
- **A low window** (less than 480 px high: a phone held sideways, all the more beside its
  keyboard) leaves nothing between a head and a foot that stay. `FormDialog` and `EditorShell` take
  the frame of a phone there, the whole screen under one bar, up to 1024 px of width (`phoneFrame`
  in `lib/phone.svelte.ts`); their fields are the same elements in both frames, so that the focus
  stays as the phone turns. Any other layer scrolls as a whole, title and buttons with it
  (`LAYER_BODY` in `ui/layer-look.ts`, the variant `low:`), and a sheet from the bottom takes the
  whole window. In any window a popover, a list to choose from, a menu and a calendar are never
  higher than the room at their button, and scroll inside (`design-system.test.ts`, the layout
  spec).
- **Name:** a dialog has its title; a popover, which a screen reader announces as a dialog too, says
  `aria-label` (what one picks there) or `aria-labelledby` (`design-system.test.ts`).
- **Widths** come from the `size` prop (`sm` 384 px, `md` 512 px, `lg` 672 px, `xl` 768 px), a
  `FormDialog`'s too (`md` unless a form needs fields side by side, `lg`). A
  `class="max-w-*"` on dialog content is not used.
- **Phone editor bar** (also in a low window): "Abbrechen" · title · the action, fixed on top. The
  body scrolls. The action is the desktop's word, "Anlegen" for something new, "Speichern" for a
  change. One longer than 15 characters ("Ins Profil von Erika") has its short verb there
  ("Übernehmen", `shortSubmitLabel`), and the body names the rest. It is `PhoneEditorBar`, in
  `FormDialog` and `EditorShell` alike, with `FULL_SCREEN` for the dialog; a picker's "Fertig" on
  a phone takes its `BAR_ACTION`. An editor whose parts save themselves (`EditorShell` without
  `action`, the account dialog) has no form around them and no footer; its bar shows the title
  and "Fertig".
- **Sheet from the bottom:** `PhoneSheet`, on `ui/sheet` with `side="bottom"`: a grab handle,
  the title and its close button (an X, "Fertig") fixed on top, 85 % of the screen high (the
  maintenance, whose rows stay, as high as it needs up to that: `fit`), what stays at the bottom in
  `footer`, whose buttons go below each other where they do not fit;
  `text-base`; no field takes the focus when it opens (the sheet itself does). Pulled down by the
  handle or the title it follows the finger and closes past 96 px or when flicked, else it springs
  back; the close button stays the way for everyone. The pickers (`PickerShell`, `TagPickerDialog`)
  and the filters use it; its classes are written nowhere else.
- **A choice by searching:** `PickerShell` holds the search and its list (`ui/command`): a
  popover at its trigger on desktop, on the phone a `PhoneSheet` named by its `title` with an
  X, the search 48 px high and rows of 48 px. No popover holds a `Command` by hand
  (`design-system.test.ts`).
- **Steps:** an editor of several steps (`EditorShell` with `stay` and `back`, "PDF bearbeiten")
  leads on with its primary action ("Weiter", which may say what follows: "Weiter: 3
  Dokumente") and takes effect only in the last ("Übernehmen"), after the question what it does
  (`ChangeDialog`, as a document's form asks before saving; see [Page stack](#page-stack)). A
  later step has "Zurück" (`ghost`) at the start of the footer, apart from "Abbrechen" and the
  primary action; on the phone "Zurück" stands instead of "Abbrechen" in the bar. Going back
  keeps what was done; the browser's back button does the same.
- **A field to work on:** an editor whose body is a field of things to work on ("PDF
  bearbeiten") keeps its tools in place: `EditorShell` `top` stands fixed under the title (a line
  below, `bg-card`), `bottom` fixed under the body, and only the body scrolls, on `bg-background`.
  `footNote` says at the start of the desktop footer how the body is worked (`text-meta`, muted).
- **A second way out:** `FormDialog` takes `alternative`, an action that finishes the dialog
  as well, without asking (rejecting an open identifier beside taking it over): `outline` at the
  start of the footer; on the phone below the fields. While either runs both are held, with
  "Abbrechen", and the error is that of the last one. What it finishes with may still be missing
  (`disabled`).
- **Delete in an editor:** a `FormDialog` or `EditorShell` with `ondelete` shows "Löschen" at the
  start of its footer, apart from the two actions, and asks with `ConfirmDialog`; held while the
  dialog saves. Where deleting has another word, `deleteLabel` gives it ("Widerrufen" of an API
  token). An `EditorShell` without an action of its own but with `ondelete` (something nobody
  changes, only removes: an API token) has a footer on desktop too: deleting at its start,
  "Fertig" (`default`) at its end.
- **Only to read:** who may create a kind of master data but not maintain it opens an entry that
  exists to read it (`MasterDataDialog`, `FieldDialog` with `readonly`): the title is its name,
  the description says who may change it ("Nur zum Ansehen: ändern darf, wer Kontakte pflegt"),
  the fields stand in a `fieldset disabled`, chips without ✕ and without what adds one (`TagPicker`,
  `ChipInput` `disabled`), a template shows as its text (`TemplateInput` `readonly`), and nothing
  saves, deletes, exports or computes anew: no form, no footer, "Fertig" in the phone's bar, as an
  `EditorShell` without `action`. A field's values stay a list to read.
- **An action in the head:** `EditorShell` `headAction` stands left of the X, an `IconButton`
  only ("Exportieren", see [Presets](#presets)); on the phone beside the tabs, or alone at the
  end of a row without them.
- **Dialog footer:** see [Patterns](#footers).
- **Beam:** the one sheet from the right with content (see [Beam](#beam)), with one exception:
  the template editor (`TemplateEditor`) opens from the right too, beside the
  form whose field it writes, up to 672 px wide and the whole screen on a phone. Its footer is
  a dialog's ("Abbrechen" `ghost` before "Übernehmen"), its lists are cards, and it keeps the
  safe areas free. A value or a filter goes in whole; one the template has no room for is left
  out, and a toast says so. A template field's adds two cards after the fields: "Serie" (the document
  before in the series) and "Bezüge" (per type documents refer to, or that the reference has,
  the related document and the list of them), each with its `SectionTitle` `tip`.
  A rule by date shows in the previews under its templates and as the editor's first reference
  the document its date row names (the picker changes it in the editor); without one, the newest.
- A dialog title names its object: "„Stromrechnung Oktober“ löschen", never a bare "Löschen".

### Beam

The Beam shows a document's pages without leaving the place: wherever Lekto names a document or
claims something from one, a person sees it with one tap. `Beam.svelte`, mounted once in the
app shell, on `ui/sheet` with `side="right"`: 640 px on a desktop, the whole screen on a phone,
modal, over a dialog too.

- **Pages are images with names:** in the document view and in the Beam each page is an image
  named "Seite 1 von 3", and the region of the pages says where their text stands (unseen, for
  a screen reader): under "Text" in the document view; the Beam, which only shows, points to
  the document view (`viewer/text-hint.ts`). A page that cannot be read or drawn says so in its
  place and in its name ("Seite 2 von 3 lässt sich nicht anzeigen."); the others stand beside it.
- **It only shows:** the eyebrow "Beam", the title, a line with contact · type · date; then,
  with more than one document, the `Stepper` "‹ › Dokument 2 von 24" (keys ← →); the pages exactly as the
  document view shows them, only in another window: one component for both,
  `DocumentPages` (the archive PDF once it exists; until then the original PDF, or the page images
  where none is open; marks on the archive only), one page to a row at the start; buttons, Ctrl/⌘
  with the wheel, pinch, double click, + − 0; `design-system.test.ts` keeps `PdfViewer` and
  `PageImages` inside `DocumentPages` (and the parts below); at the bottom "Dokument öffnen", on a
  phone across the width. Editing happens in the document view.
- **A file that comes later takes the place of the one before it where the reader stands**
  (`PageViewer.exchange`): the archive for the original, a new version for the old one. Zoom and
  spot stay, the pages stand until the new ones are read and drawn; one that does not come says so
  above them (`LoadProblem`). "Vorschau, bis das Archiv-PDF fertig ist" beside the page count
  names what is not the archive yet.
- **The parts of an edit**: from "PDF bearbeiten" it shows the parts before
  they are stored, in the same sheet, head, paging and viewer (`showPages`): each part's pages as
  they are to be (turned, in their order, an added file's too, as large as page images;
  `PageImages`), "Teil 2" and its pages in the head (in the second step also what it becomes),
  "Teil 2 von 3" to page through the parts, and nothing to open. The history entry names the
  parts by a key only; their images stay in memory, so a reload closes it.
- **No shadow**: its left border and the backdrop set it off. `design-system.test.ts` keeps the
  shadow away.
- **Opening it: one way everywhere**. Wherever Lekto names a document, its
  title opens it in the Beam: the eye (`scan-eye`) before the title, both one button in the
  brand colour, medium weight, one line, cut (`BeamTitle`); a value that stands for documents
  (the identifier of a case of the holders' evaluation) does the same in mono. No title opens a
  document directly: into the document from the Beam ("Dokument öffnen"). So the Fundstellen of
  an identifier, a relation, a rule's dry run (Probelauf), the cases behind a number of the
  holders' evaluation, the similar documents of the processing, the overview's expected
  documents, the jobs, a webhook's deliveries, the existing document of a duplicate upload, the
  documents a bulk action skipped, the document a version was split off and the documents a
  stack was separated into or a part came from; in "PDF bearbeiten" a page's place below its tile
  and a part's name. The Beam pages through what stands beside it.
- **Lists of documents carry no eye:** a card or row (the documents, the inbox, search hits, the
  trash's titles) and a chip of the stream is the button itself (`DocumentLink`, `viewOrOpen`): a
  click, a tap or Enter shows the document in the Beam, a double click or a long press (a phone)
  opens it; a click with Ctrl/⌘ or the middle button opens a new tab, as on any link. A mouse's
  click waits 250 ms for a second one; a double click never shows the Beam first. From a list,
  the Beam pages through the list's page; from the stream, through the track.
- **Without a title:** the similar documents behind a signal (the check of a field) stand as
  their numbers, without the eye in the small chip; a number shows its
  document in the Beam, paging through them all, and the document checked stays where it is. An
  action that shows documents rather than naming one ("Woher gelernt?") has the eye before its
  text.
- **The eye means only this:** no other action uses `scan-eye` ("Mit dem VLM lesen" has
  `scan-text`). The mark "Im Eingang" is navigation (the inbox's view of the document), not
  viewing. `tests/design-system.test.ts` keeps both: the eye only in `BeamTitle`, before
  "Woher gelernt?" and at the end of a part of "PDF bearbeiten", a link to one document only where
  this section allows it.
- A relation shows both documents, the newer first, the number they share marked in each. A
  rule's preview shows where its text conditions hit, each labelled with its text. A hit of a
  search (the documents list with words) shows where its words stand, as the search matched
  them (the parts of compounds, the synonyms), without a label, the best place (the line with
  the most of the words) with a halo; where the meaning alone found it, a line above the pages
  says that the words are not in its text.
- **State:** the history entry's (`beam.svelte.ts`): ids only, and from a search its words
  (`page.state.words`), which go to the API in a body
  (`POST /documents/{id}/search-places`), never in an address. The back button closes it, a
  reload brings it back, paging replaces the entry. A document that is gone closes it with a
  toast.
- **"Dokument öffnen"** jumps there with the way back to here (see
  [Navigation between list and detail](#navigation-between-list-and-detail)).
- **Places:** where Lekto claims a value from a document, the Beam marks each place the pages
  show it, the one the fact was read at with a halo and its kind ("IBAN"), and scrolls there;
  it pages through the places ("Fundstelle 2 von 5"). The places come from the endpoint that
  names the fact (`occurrences`), never from a search of its own. From the inbox (a row)
  it marks the quotes of the fields that keep each document there, each with the field's name,
  the first with a halo: why it is yellow, on the page.
- **Over a dialog:** a dialog that opens the Beam keeps its state in the history entry too, so
  the back button closes the Beam, then the dialog, and the way back from a document returns to
  the dialog. The Beam lies over the dialog, which stays where it is, on a phone as on a desktop: it
  is the top layer (`z-[60]` over the dialogs' `z-50`, tooltips `z-[70]` over it), whichever
  of them was mounted last. Its backdrop dims without blur.

### Alerts

`Alert` (`ui/alert`) for notes inside a page:

| Variant                  | Use                                       |
| ------------------------ | ----------------------------------------- |
| `default`                | A plain note without tone                 |
| `note` (blue)            | Information to know                       |
| `tip` (blue, light bulb) | A recommendation (e.g. read with the VLM) |
| `warning` (yellow)       | Something to check before going on        |
| `caution` (red)          | A risk or a failure                       |

Every box that tells something with a tone is an `Alert`, never one drawn by hand: the lens changed,
the review banner and a failed step of a document, the notes of its steps and rules, a space others
do not see, the cut stream, the sign-in error, the search note of the documents list. One look:
`rounded-xl`, `px-3.5 py-3`, the variant's icon (a `note` always `Info`); text and buttons in the
body, with `class` for a row (`flex flex-wrap items-center`). A button in an alert is a `Button` of
its variants, never coloured in the alert's tone; its action is the primary one. A `warning`
and a `caution` are `role="alert"`, the others `role="note"`; one that changes and is no alarm
passes `role="status"`. Not a hint and so no `Alert`: the figures of the search check,
`StatTile`s in the tones of the lanes ("Cards").

Toasts (`svelte-sonner`) confirm an action that has finished ("Gespeichert.", "3 Dokumente
eingereiht.") or report an error of an action. Each ends with a full stop, also a short one
(`messages.test.ts`); a state over a second line ("Fertig", below it what a rule changed) and the
words on its buttons have none. One toast waits for the person instead: a new version of the app
([App](#app)). **A toast never replaces a load error on the page.** A toast stays within reach above
a dialog or a sheet: it takes the tap (to answer it, to close it), and a tap on it is none on the
page behind, so the layer stays open (`lib/toasts.ts`).
Toasts stand at the top in the middle, just below the header (`position="top-center"`, 12 px
under its 64 px and its line, 8 px on a phone, where they take the whole width). Above an open
dialog one toast fits into the gap over its top ([Dialogs, sheets, editors](#dialogs-sheets-editors)). No toast
where what an action made stands where the person acted: a contact, type or tag made for a
picker (the dialog a field opens for a name not there yet) stands in it.

### Help and tooltips

- **Help of a field or section:** `InfoTip` or `HintLabel`, an info button beside the label that
  opens the text; the title of a section or card with help is `SectionTitle` with `tip`. The visible text stays what one needs to read the view.
  What a section, card, group or part of a form is or how it works stands behind its info
  button, never as a muted line beside or under its title (`design-system.test.ts` checks the
  title); visible stay what tells a state, what an action is about to do, what a value must look
  like, and the legend of a chart. Help text holds
  about 200 characters; `messages.test.ts` refuses one above 220 (a key ending in `_info` or
  `_hint`). Longer explanations belong in the documentation.
- **Tooltip** (`Tip`): the name of an icon button (through `IconButton`), the names of the
  options of `Segmented`, the inbox mark of a card, the name and count of a bar of the period
  axis (a year, "Früher", "Später", a month), the path of a tag on its chip, and the name and key of a
  button or a tab with a shortcut ("Keyboard shortcuts").
- **No tooltip of the browser**: no native `title` anywhere, also not on an
  element a component hands it to. Every form says `novalidate`: no bubble of the browser's
  checking shows either; the API's reason stands at the field. In its place:
  - **Text that may be cut off** (a name with `truncate`, a lane's title with `line-clamp-2`):
    `CutText`. It measures as the pointer comes and shows itself in full as the tooltip only
    where it is cut off. A document's title in the Beam's link (`BeamTitle`) shows itself and
    has none. A text that may be cut off starts at the left: the "…" of one that ends at the
    right falls outside its box (`design-system.test.ts`).
  - **What is no control** ("+3" for the rest of the tags, a type's title pattern behind the
    word "Titelmuster", the bar of a page in the processing details): `Tip`. It opens on hover
    alone and stays out of the tab order; what it says is reachable another way (the document,
    the entry's dialog).
  - **The options of a picker** (swatches, icons): one `TipGroup` around the grid, each option a
    `TipOption`; one box for the grid, not one per option.
- **The info button acts in a form that is off too** (a dialog one may only read): it is a
  `role="button"`, which a disabled `fieldset` leaves alone.
- Information is never available only through hover. On the phone a tooltip's content must also be
  reachable another way (label, sheet, detail).
- **One box at a time**: a tooltip or an info tip that opens closes the one
  shown before in the same moment (`tips.svelte.ts`); a tooltip goes without fading out. While
  one shows, or for 300 ms after it went, the next tooltip shows without its delay.
- **A focus opens a tooltip only when Tab brought it.** A dialog or the Beam that hands the focus
  back to the button that opened it leaves its tooltip closed; so does a focus set by a script.
  A pointer resting where it clicked opens no box either, also when the dialog it opened closes
  beneath it; it opens once the pointer moved.
- **Tooltips are built with `Tip` and `TipGroup` only**, which keep these rules. `Tip` builds the box
  when the pointer or a focus by Tab first comes, not with its element: a list has hundreds of icon
  buttons (`design-system.test.ts`).

### Resubmission and retention

A document's resubmission, its retention date and the state hidden (`lib/resubmission.ts`).
Today is the server's day, in the time zone of `TZ` as the core counts it
(`lib/server-day.svelte.ts`, loaded once with the user; the browser's until then): due, expired,
the quick picks and the first day a resubmission may take, the deadline of a lens on its cards and
in its groups, the periods of the filters that move with the day. What shows it goes on with the
day at midnight, and when one comes back to the tab. No component counts a today of its own from
the browser's clock (`tests/design-system.test.ts`, [Exceptions](#exceptions)).

- **In a list**, `DocumentStateMarks` after the tags of a row and a card: the clock (`AlarmClock`)
  with the day as dd.mm (`muted`, `yellow` once due; only its editors get one), "abgelaufen"
  (`red`) once it is kept until today or before, "ausgeblendet" (`muted`, `EyeOff`). A hidden
  document dims its preview (`opacity-60`) in a row and a card, its icon as a relation
  ([Tokens](#tokens)).
- **The row menu** (`DocumentRowMenu`, "…" at the end of a row of the documents list, editors, not
  in the selection mode): "Öffnen", "Wiedervorlegen …", "Ausblenden" or "Einblenden", then "In den
  Papierkorb" after a separator, with the toast of the [trash](#trash). The bar of the list carries
  the same under "Mehr".
- **"Wiedervorlegen"** (`document/ResubmitDialog`, a `FormDialog`): `Segmented` "Morgen · In einer
  Woche · In einem Monat · Datum" (a week to start with), the day with its weekday and the time of
  the daily run below, live; the note with its count. Without a rule on the resubmission that
  reaches the document a `note` alert says that nothing happens on the day, with "Regel anlegen"
  (the rule editor filled in, nothing saved). For many documents it names how many and that it
  replaces what each has.
- **The document view**: "Wiedervorlegen" (`AlarmClock`, `outline`) in the head beside the menu,
  "Ausblenden" or "Einblenden" in the menu. `document/HiddenBanner` below the head of a hidden
  document says since when and by whom or which rule, with "Einblenden" (the one call to act, as "Wiederherstellen" at the trash banner; editors).
  `document/KeepingCard` in the properties tab: the resubmission (editors) with its day, "fällig"
  (`yellow`), "Ändern", "Entfernen", the note and who set it; the retention date with where it
  comes from, "abgelaufen" (`red`), "Ändern" and "Zurücksetzen" when set by hand, and each period
  that reaches it below, "gilt" at the one that holds.
- **"Aufbewahren"** in the dialog of a type, a type group and a document tag: `Segmented` "Keine
  Frist · Frist · Unbefristet", below it `rules/DateTrigger` with `purpose` `retention` (the document
  date, the day it came in, date fields; the period in words, no run, no sample); a changed one
  of an item that exists says for how many documents it holds, a `warning` alert where some would
  be expired at once; without being an admin, that only admins see it. Lists show a period as a
  `muted` badge or a fact "Aufbewahren: 10 Jahre".
- **The inbox**: while the resubmission is due, a review a rule on the resubmission asked
  (`by_resubmission`, a rule switched off since too) carries the clock and the day it was set,
  and "Später" (`outline`, `AlarmClock`) beside "Bestätigen" asks the day anew with the note kept,
  and moves on as confirming does. Both stand from the first drawing, without another request.

### Document card

The grid card "contact on top":

1. **Head:** the contact's avatar (logo or initials) and name. Right: the inbox mark as a small
   badge (icon, tooltip "Im Posteingang", link to the document in the inbox), when it stands there.
2. **First page:** the page image (`DocumentThumb`, white paper in both modes). The page count sits
   bottom right as a glass mark (`.mark-glass`). Nothing else covers the page: the card itself
   opens the Beam ("Beam", "Opening it").
3. **Body:** the title (bold, two lines, hyphenated), type with icon and date, then topic, tags
   and groups as chips in one line (three fit) with "+n" for the rest. Lens card fields
   (`CardFields`) follow below a line.

`DocumentRow` (list) shows the same parts in a row: thumbnail, title, contact and type, tags;
`InboxRow` (inbox) is a `DocumentRow` with the document's state and its actions. Card and row
share what opens them (`DocumentLink`) and what they name (`documentParts`).

A card is named by its title, contact, type and date; a screen reader hears the rest after that as
its description, the states first ("fällig", "abgelaufen", "ausgeblendet"). `DocumentLink` takes a
name of its own (`labelledby`) only with what describes it (`describedby`).

### Overview tiles

The overview (`/`) shows what waits for someone as tiles in a grid: two to a row below `lg`,
also on the phone, three from `lg` when there are three, four two by two; an odd last tile takes
the whole row below `lg`. A tile is a `Card` (`md`): an icon and its
`Card.Title` (the place's name), the big number (`text-figure`, `tabular-nums`) with what it
counts (the jobs' tile: the badge "Alles läuft" or "Kein Worker nimmt Jobs" while none failed),
badges in their tones where there are any (icon and word for a lane, a failed kind), and at its
foot the way there, a `brand` link with an arrow ("Zum Posteingang"). No line of detail under
them: not "Nichts offen.", not what is in processing, not when a worker last
started a job. Badges on a tile are not links. The way to the
documents is no tile: "Zu den Dokumenten" (`outline`, `FileText`) stands in the page's head.
While a tile loads it shows a `Skeleton` in the place of the number.

On the phone a tile stays flat: padding `p-4`, below 390 px its name under icon and chevron, on a
line of its own; the word beside the number
(under it only where it does not fit), a lane's badge with icon and number, its word for screen
readers, all lanes in one row; a failed kind is cut short, "Kein Worker nimmt Jobs" wraps. The
whole tile is the way there: the link takes the tile (`absolute inset-0`), its words for screen
readers, and a chevron ends the tile's head; a control inside, the retry of a `LoadProblem`,
stands above it (`relative z-10`).

"Kennungen" (the suggestions alone, no to-do) is a tile for admins, also with none ("0
vorgeschlagen", like "0 offen"). The page asks for its counts.

"Vorschläge" (`MessageSquarePlus`) is a tile for who may create a kind of master data: the open
proposals of the kinds they create ("3 offen", also "0 offen"), a `muted` badge per kind with any
("2 Kontakte", "1 Dokumenttyp"), and "Zu den Vorschlägen". It loads again when a proposal
changes.

### Filter bar

The filters of the documents:
beside the list, under the lenses, one card (`FilterPanel`); below the desktop the same in the
filters' sheet. Where lenses and card are higher than the window, the sidebar scrolls as a whole;
the card keeps its height and is never cut to fit (`tests/e2e/layout.spec.ts`).

- **A search over every value** first (`FilterSearch`, a `SearchField`, `sm` beside the list, the
  key F as `ShortcutKeys` at its end): years, contact groups, contacts, type groups, types, topics, tags,
  spaces, fields. While words stand, its matches stand in place of the rest, under the name of
  their kind, each in its form (a group, topic or tag its chip, a contact with its
  `ContactAvatar` and first group, a type with its `TypeAvatar`, a year, space or field with its
  icon on `bg-panel`), its count or a check where it is chosen. The matched letters are marked
  with their text colour as ground (`bg-current/15`) and `font-semibold`. A combobox: the arrows
  move the mark, Enter takes the marked match (the first at first), a match taken toggles its value
  (one left out it lets go; a field is the condition that it has a value) and empties the field, the focus back in it (not under a finger, `pointer: coarse`), Escape
  empties it. The key F (not while one types) goes into it, and opens the collapsed bar first; "Kein
  Filter passt zu „…“." where nothing matches, as a status below the list (`role="status"`); the
  check of a chosen match is read as a word.
- **Period** then: its name, and what is chosen as a removable chip, else "Alle Jahre"; under it the
  choice of the period (`PeriodFacet`): the quick picks as toggle chips in one row of three, then a
  bar for every year from the oldest with documents in the archive to this one, whatever else is
  chosen (the page asks the facets without a filter for it),
  each as high as its share of the choice (`bg-primary/40`, the chosen ones `bg-primary`, a year
  without documents in the choice a line). Where five years or more without documents lie between
  two years of the archive, the axis begins after the last such gap up to this year, and every year
  before it stands in one bar "Früher" before the axis, a small gap apart, as high
  as the documents of its years in the choice, its name and count as for a year ("Früher, 1950 bis
  2009: 3"). Its counterpart "Später" stands after the axis and gathers every year after such a gap
  behind this one ("Später, 2027 bis 2062: 1": a date read wrong); a nearer later year is a bar of
  its own. The axis holds twenty
  years at most, this one always among them: what lies before the last twenty goes to "Früher" too,
  gap or none; "Früher" and "Später" stand
  no higher than the highest year and set no scale of the years. A tap chooses the year, a tap on a
  second year the years from the one to the other ("2017 bis 2026"), a tap on the chosen year lets
  it go; a tap on "Früher" or "Später" chooses its years ("1950 bis 2009"), a second lets them go.
  Each stands chosen while the chosen years reach into its years (an old address too), and a tap on
  a year then chooses that year alone. The keyboard reaches one bar, this year's first, and steps
  with the arrows, "Früher" first, "Später" last. Below the axis its first and last year, from nine
  years on also the middle one under its bar; under the bars "Früher" and "Später" their word, on a
  desktop and on a phone, before the first and after the last year, which moves on where the word is
  wider than that bar and the gap beside it: the two never touch; a year's name and count as its
  tooltip. A chosen
  year shows its months as bars; under all "Ohne Dokumentdatum: N". On a phone two handles
  (`slider`, 44 px, arrows and Home/End) choose the years, "Früher" and "Später" among them (a start
  on "Früher" from the oldest year, an end on it up to the year before the axis; a start on "Später"
  from the year after the axis, an end on it up to the newest); at both ends every year counts, the
  undated ones too.
- **A row for each kind** there is something of, divided by lines: Kontakt (groups and
  contacts), Dokumenttyp (groups and types), Thema, Tags, Space (where there are several),
  Status ("Im Posteingang"), Bedingungen; a row with a chosen value stays. The name
  (`text-sm font-medium`, one width), what is chosen as the chips that let it go (a tag, topic or
  group its `TagChip`, a contact a `selected` chip with its `ContactAvatar`, a type with its icon,
  the rest `selected`; one left out marked, "Ohne …" as its pill, a condition with its icon; see
  [Chips](#chips)), else "Alle" (the conditions: what they look at, "Feld, Fakt, Bezug, Herkunft,
  Lens"), and at the end a "›" (`IconButton`, `ghost`) that opens every value of the kind. Within
  a kind one of the chosen must match (tags all of them), none of those left out.
- **The dialog of a kind** (`FilterDialog`, `size="lg"`; on a phone a `PhoneSheet`): its title
  the kind, under it how many documents the choice leaves ("Dokumente in dieser Auswahl: 123",
  none while searching by words). Groups as `FacetChips`; contacts and types as rows
  (`FilterValues`): box, avatar (`ContactAvatar`, `TypeAvatar`), name with its groups below,
  count, and behind the row a bar (`bg-secondary`) as long as its share; those chosen first, then
  the rest, each most first, in two columns from `sm`; those without documents in the choice
  folded at the end (`FoldedGroup`).
  Topics and tags as `FacetChips`, the spaces as plain ones, the status one chip "Im Posteingang".
  Each value has three states, a tap moves it on: chosen, left out, neither. A row's box is
  ticked, holds a dash in the warning colour (`aria-checked="mixed"`, "nicht" to hear) or is
  empty; a chip looks as in its row. Under the values of a contact, a type, a topic and tags a
  toggle chip "Ohne Kontakt" (…), with the count of the documents without one where the facets
  have it: the documents that lack the kind count too (with chosen values: one of them or none).
  The chips stand most first as the counts were when the dialog opened, and keep their places
  while it is open: a choice changes the counts, never the order.
  The rows stand as the choice was when the dialog opened, those chosen then first, and keep
  their places while it is open: one chosen there stays where it stands (among the folded too),
  one let go as well; the next opening puts it in its part. Their counts stay meanwhile: a
  contact or type counts without the choice of its kind, and a group chosen narrows the rows to
  its members, whose counts it leaves as they were.
  The conditions (`FilterConditions`) are the tree of a rule's conditions (`ConditionGroup`,
  `ConditionRow` with `subjects` and `lenses`) on what no row has: a field, a fact, a relation,
  the channel, the mail and the folder a document came with, a lens ("ist in", "ist nicht in");
  no text (the search finds it), no pattern. A complete condition applies a moment after the
  last change, a half one waits ("Eine unvollständige Bedingung wirkt, sobald sie vollständig
  ist."). Each item of a root "Alle" is a chip of its own, a group or another root one chip in
  words; one let go takes the rest of them. The changes of the conditions go one after the
  other: one made while another is being sealed (a second chip, a field of the search) waits and
  starts from what that one leaves; the dialog opened then says `Loading` until it is through.
  Conditions the API has not told yet (after F5, by a link) are not none: a field of the search
  waits for them, the dialog says `Loading`. Those it refuses to tell the dialog names, and new
  ones replace them. The field of an older address (`field`, with the period of its value) and
  its facts (`fact`) stand as chips among the conditions, to let go.
  Choices apply at once; "Auswahl leeren" lets go of the kind, "Fertig" closes. Closing seals a
  change still waiting at once; clearing empties the tree, and no answer of a seal already asked
  sets the conditions again. What the API refuses stands under the tree; where the dialog has closed
  by then (the seal on closing) a toast says it, with the reason.
- **"Häufig in dieser Auswahl"** under the rows, while counts are known: the most frequent
  values that narrow the choice further, the four with most of two contacts and two types
  (only while none of their kind is chosen), one topic (likewise) and two tags. Filter toggles as in
  `FacetChips`, off; a tap chooses the value, which then stands in its row. A contact's chip carries
  its `ContactAvatar` (`xs`) in the place of the icon, a type's its icon.
- **The foot:** how many documents the filters leave of all ("123 von 12.345 Dokumenten";
  unfiltered "Dokumente: 12.345"; none while searching by words, as in the dialog) and
  "Zurücksetzen" (`ghost`, disabled while nothing is chosen).
  The sheet of a phone has its own foot instead.
- The chips above the list show what is chosen only where the bar does not stand beside it
  (collapsed, below the desktop), each as in its row (`ChosenFilterChip`: a contact with its
  `ContactAvatar`, a type with its icon); a selection's chip always.

### Lenses

`Lenses` lists the user's lenses as links: "Alle Dokumente" first, then "Papierkorb" (`Trash2`,
[Trash](#trash)), then after a line (a `border` line, a divider in the chips) the user's own. The
first two stand in their place however many lenses follow. Above the documents' filters a
navigation without a card under the eyebrow "LENSES" (`list`), on the phone and with the filters
collapsed a row of chips (`chips`). In the list, more than five lenses scroll in a column of
their own, five high, without a scroll bar and with a fade at the cut edge as a sideways row has
(`downwards`, `DOWNWARD_FADE` in `lib/sideways.ts`); the open one is brought into view where it
is hidden or under a fade. The eyebrow, "Alle Dokumente" and "Papierkorb" stand above it, so the
filters stay close below. From two lenses on, "Lenses ordnen" (`ListOrdered`, `ghost`, beside the
"+"; among the chips "Ordnen" after "Neue Lens", `add`) opens `LensOrder`, a `FormDialog` `sm` with
the lenses as an `OrderList`. A new lens comes last. The chips scroll sideways as they did. On a
desktop a count in `text-xs text-muted-foreground tabular-nums` stands beside each name, "Alle
Dokumente" counted too: counted with the list, again on events and on a switch of the scope. The
chips show none, but for the trash's.

### Sums

A lens whose cards show amount or number fields adds them up (`lib/sums.ts`), an amount per
currency (`2.931,40 € + 89,00 CHF`, the currency of most documents first), exactly:

- **Head:** after "Dokumente: 15", per field "· Rechnungsbetrag **2.931,40 €**" (the sum in
  `font-medium text-foreground tabular-nums`), over all hits (`GET /documents/sums`), loaded with
  the facets. None while words search, as the facets count nothing then.
- **Group:** the `GroupTitle` names after its count the sum of the documents it shows (`sum`),
  like the count over the loaded page; a single field without its name.
- **Selection:** the hint of `DocumentsBulkBar` names the sums of the chosen documents with their
  fields' names; with all hits chosen, the head's.

## States

Every view that loads has these four states. Each looks the same everywhere:

| State             | Component                                                              | Notes                                                                                                                                                                                                                                      |
| ----------------- | ---------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Loading           | `Skeleton` in the shape of the content, or `Loading` (`role="status"`) | The page header stays                                                                                                                                                                                                                      |
| Empty             | `EmptyNote` (dashed box, `action` for the way)                         | Says what would be here and how it gets here; a link or button to that action where there is one. Where only a choice leaves nothing (a view, a kind), it says that, never that there is none                                              |
| Empty, small      | `EmptyNote size="sm"`                                                  | Inside a dialog or beside a field: no identifiers yet, nothing assigned                                                                                                                                                                    |
| Empty, in a panel | `EmptyNote compact`                                                    | An empty list inside a panel or a dialog's body (the open identifiers, the cases of the holders' evaluation, the expected documents): the box, less tall                                                                                   |
| Empty, in a card  | `EmptyNote size="line"`                                                | Inside a dense card (facts, relations, tokens, a card of the system tabs): the words alone as a line, `text-sm`, muted, `py-2`; its `class` only takes the inset or the rule of the rows around it                                         |
| Drop files        | `EmptyNote compact` with `icon` and `action`                           | The upload dialog's drop zone; `border-primary` while files are over it                                                                                                                                                                    |
| Drop here         | `EmptyNote` with `icon`, `border-primary`                              | The inbox while files are dragged over it: where they go                                                                                                                                                                                   |
| Error             | `LoadProblem` (`role="alert"`, "Erneut versuchen")                     | On the page, not as a toast. A detail page keeps its header and back link                                                                                                                                                                  |
| Error, later      | `PanelState`, or `LoadProblem` above what was read before              | A reload that fails (another choice, an event, the interval of a tab that refreshes): the old values stay, with what is typed among them, and the problem says they are old. Only what is gone or out of reach leaves (`describeLoad`)     |
| Not found         | `LoadProblem` with the way back                                        | Never a dead end. In the page's own words ("Diese Regel gibt es nicht, oder Du darfst sie nicht sehen."), also for an address without a readable id, and without "Erneut versuchen", as for what the caller may not (403) (`describeLoad`) |

Two empty notes carry the owl ([Logo and owl](#logo-and-owl)).

**Rejected or discarded** stays in view, struck through: `text-muted-foreground line-through`, with
its word for a screen reader. So stand an identifier or a fact a person rejected, and, in the
prompt dialog, the part of a model's answer Lekto did not read (the text around the last JSON
object of an answer that corrected itself), with a line above that says so.

## Patterns

### Footers

The same order everywhere, dialogs and page forms alike: right-aligned, **"Abbrechen"** (`ghost`)
then **the primary action** (`default`). A destructive confirmation puts the destructive button in
the primary place. While the action runs, both buttons are held (`ConfirmFooter`, `AsyncForm`): a
`Button` with `busy`, never `disabled` ([Focus](#focus)). Nothing else closes the dialog either (the
X, Escape, a click beside it). On the phone a full-screen editor carries the same two actions in its
top bar.
**Why it failed stands beside the button** that ran it and never scrolls away (`role="alert"`):
above the footer, on the phone under the bar on top.

### Saving and leaving

- Forms save with "Speichern" or a verb that names the result ("Speichern und Probelauf",
  "Anlegen"). An action that takes effect at once (a switch outside a form, a chip) needs no
  save. A switch that saves alone follows the press, and goes back to what the server has where
  it was refused (`lib/kept-choice.svelte.ts`).
- **A dialog closes once the server has confirmed**, after saving as after deleting; the list
  behind it loads again meanwhile. What was deleted is out of the list at once (`without`).
  Something new or changed comes with the loaded list; a changed row stands there at once where
  the server's answer holds all of it (`withChanged`: a space, a role, an intake channel).
  Restoring a user alone waits for the list: the focus goes to their new row.
- **Missing fields are marked when sent.** A form whose missing parts are not seen at a glance
  (a rule, a webhook, a new API token) keeps its button active: sent with a field still to fill
  or fix, it marks the field (`aria-invalid`, with words where the mark alone does not say
  what), says "Bitte prüfe die markierten Felder." beside its buttons and gives the first
  marked field the focus (`FormIncomplete` in `AsyncForm`).
- **Unsaved changes are guarded.** A form with changes asks before the user leaves it: by a link,
  a tab, the back button, closing the dialog or closing the browser (`beforeNavigate`,
  `beforeunload`). The question is a `ConfirmDialog` with "Verwerfen" and "Abbrechen", asked once
  even where a form and a dialog over it both hold something (`UnsavedGuard`). What takes the form
  away otherwise (signing out, a new version of the app, the trash) asks before it does anything
  (`unsaved.before`). A session that has ended asks nothing: nothing could be saved without it,
  and the page would stay in sight.
- **The back button does what Escape does.** It closes what is open over the page, the topmost
  first (a dialog, a sheet, a menu, a choice, a calendar, the box of an info button opened by
  hand), and leaves the page only once nothing is. The page, its address, its place and the focus
  stay. What Escape does not close stays here too: typed text is asked about, a dialog whose action
  runs waits for it, and over the question the button closes the question alone. What opens says so
  with `closesOnBack` (`lib/open-layers.svelte.ts`), in the roots of `ui/` and wherever a component
  takes one of the library itself. What stands in the history entry (the Beam) says `byEntry`: the
  step closes it. The app's own steps in the history go through `goInHistory`. Forward and a jump
  over several entries leave the page as a link does. What the app's frame holds over the page
  ("Tastenkürzel", "Hochladen", the skipped documents) closes with the page too.
- **An answer takes nobody back.** Who went on while something was saved, deleted or switched stays
  where they are, and what they see now keeps its state; a toast says what became of it, an error
  too (`stillHere`, `lib/still-here.ts`). What is shown once and nobody saw (the secret of a
  webhook, a new token, recovery codes) is named there, with what shows a new one. In the source a
  `goto` after an `await` stands behind `still()`, as does what leads to a page elsewhere (the
  sign-in at a provider), and whoever has a `SecretDialog` asks it too.
- **"Abbrechen" of a form that is a page is a link** to where one came from, with `data-discards`:
  followed, it drops the changes unasked. Opened in another tab it drops nothing, and every other
  link to the same address asks.
- **A dialog with a form** (`FormDialog`, `EditorShell`, the template editor) asks the same
  question before Escape, the back button, a click beside it, its X or leaving the page close it
  over what was typed. With nothing typed it closes with the page. Typing counts, in a text field
  or an area; a tick, a choice or a search does not. The work on the pages in "PDF bearbeiten"
  (turned, moved, removed, cut, added) counts too, as long as there is something to undo.
  "Abbrechen" and the phone's bar close at once, as "Abbrechen" of a page form does. An editor
  whose parts save themselves says whether one holds something unsaved (`dirty`); a dialog whose
  text is nothing to lose (a code) is `guarded={false}`.
- **A secret shown once** (`SecretDialog`) is guarded the same way until it was copied, in words of
  its own: "Hast Du es gesichert?" with "Ist gesichert", the button that also closes the dialog
  unasked. Beside a webhook's renewed secret, and on the webhook's page, stands until when the old
  one still holds, as long as it does.
- **What a dialog gives to be copied** (a secret, an address, a preset, a prompt) says in the
  dialog that it could not be: beside the buttons, or under the value itself (`SecretDialog`,
  `PresetExportDialog`). The browser copies only over HTTPS; the text stays there to be selected.
  Elsewhere a toast says it (`copyText`).
- **A change is the person's own:** what they changed since the form started. What a form
  starts with (the model's suggestions in the inbox) is no change, even where it differs from
  the stored document.
- **The form of a document follows it.** An event loads the document again while someone types
  (`lib/document-draft.ts`): a field the person left alone takes the new value, one they changed
  keeps theirs, and only what they changed is sent. Where both changed the same field, a line under
  it names the new value, `TriangleAlert` and "Inzwischen geändert: Stadtwerke Musterstadt" in
  yellow (`meanwhile` of `FieldShell`), until both say the same.
- Panes of the document page keep their state while hidden: showing another pane (on a phone
  the bar Seiten, Text, Angaben, Fakten) asks nothing (`keepsForm`); another tab does.

### Destructive actions

Delete, remove, revoke, leave and hand over **always** ask with `ConfirmDialog`. This includes
removing a space member and a relation. The dialog names the object and the consequence. Where rules
use what goes, one sentence of it says what becomes of them, without a number or a name: "Regeln, die
es nennen, werden pausiert.", or that they go with it. The options of a field say the same in an
`Alert` `note` below them once a saved one is taken out or renamed.
Destructive actions are in editors and on detail pages, not in list rows. Only a row without an
editor of its own carries its action itself, as an icon button: a member of a space (✕), a device
that gets notifications (trash can), a space one may leave ("Verlassen"). Putting a document in the
trash is no such action: it can be undone, so it does not ask ([Trash](#trash)).

The row that is gone takes the focus with it. `focusAfterDelete` (`lib/after-delete.ts`) gives it to
the button that makes a new entry of the list (for a member or a relation, the field that adds one),
without one to the list's title.

### Trash

A deleted document lies in the trash (`lib/trash.ts`) until Lekto deletes it for good.

- **Into the trash** without asking: "In den Papierkorb" in the document's menu (key `#`) and in
  the bar of the documents list. The toast says where it lies ("„Strom“ liegt im Papierkorb.",
  "3 Dokumente liegen im Papierkorb.") with "Papierkorb" (`cancel`, on the left: the way there)
  and "Rückgängig" (`action`, on the right: restore). Where some of the chosen documents were
  skipped, the toast still says where the others lie, names how many were skipped (the bar keeps
  their "Details") and "Rückgängig" brings back only those. It runs beside the bar's next action,
  and a toast says how it ended, also once the page is left. Every hit of a search and filters goes
  after a `ConfirmDialog` with the count, without "Rückgängig".
- **The way there**: "Papierkorb" in the documents list's lenses, right after "Alle Dokumente"
  ([Lenses](#lenses)), with how many lie there as the lenses show theirs, in the chips too; none at
  nought. No button in the head: it is full enough.
- **The page** (`/documents/trash`): the way back to the documents, the title, a subtitle with the
  count and how long the trash keeps a document. A `ui/table` on a desktop (Dokument with contact ·
  type below, "Kein Kontakt" as on the cards, Space, Gelöscht with the reason and the time below,
  Endgültig weg with "in 30 Tagen" below, and "Wiederherstellen" `outline` `sm-phone-icon` at the
  end; the other columns narrow, so the document has room), rows on a phone and a tablet; "Mehr
  laden" below. The title with the lines below it is the link of a list (`DocumentLink`, no eye,
  named by the title; at least 40 px tall on a desktop), as a row or a card of the documents is: a
  click shows the document in the Beam, a double click or a long press opens it. "Auswählen"
  (`ListChecks`, `aria-pressed`) turns on the selection mode: a `ChoiceBox` before each row and the
  `SelectionBar` with an X, the `SelectionChooser` as in the documents list ("Diese Seite
  auswählen", "Keine auswählen", "Auswahl beenden"), the count, the hint while none is chosen, then
  "Endgültig löschen" (`outline`, destructive text, admins only) and "Wiederherstellen" (`default`,
  last; it works once a chosen document may be restored, the API skips the others). While an action
  runs and after it the bar says what the one of the documents list does: the `Progress` in place
  of the actions, then what was skipped with "Details" (by the titles of the list), also where no
  action is left. "Endgültig löschen" asks. In the mode a tap anywhere in a row chooses it, as in
  the documents list; the box stays the way of the keyboard. A reader, who may neither, is offered
  no "Auswählen".
- **A document in the trash** is read only: no pen, no menu, no move, no form, the badge "Im
  Papierkorb" (`muted`, `Trash2`) in place of the lane. `document/TrashBanner` below the head
  says since when and why it lies there and when it goes, with "Endgültig löschen"
  (`destructive`, admins, asks) on the left and "Wiederherstellen" (`default`) on the right. A
  relation with a document in the trash dims its icon (`opacity-60`, [Tokens](#tokens)), "im
  Papierkorb" before its type.
- **A file that lies in the trash** and comes in again waits red: `document/TrashTwin` in the
  form, a `caution` alert in place of the failed step's, names the old one (or says that it lies
  in a space the person does not see) with "Trotzdem aufnehmen", "Altes wiederherstellen" (its
  editors) and "Verwerfen" (`destructive`). "Verwerfen" asks with `ConfirmDialog` (the title
  names the new document, the text says that it is deleted for good, past the trash, and that
  this cannot be undone): unlike the trash, it has no way back.

### Settings

The settings: the account card (name, user name, role), then a `TabBar`
Profil · Anmeldung · Benachrichtigungen · API-Tokens · Kennungen bei Kontakten (`?tab=`; without it the first, after
linking an account came back with an error the sign-in), the last with its count.

- **Profil:** display name, other names, birth date, e-mail, own identifiers; below, the card
  "Tastenkürzel" (`#shortcuts`): the switch of the shortcuts of a single key (`SwitchRow`) and
  "Alle Tastenkürzel anzeigen" ("Keyboard shortcuts").
- **Anmeldung:** password, second factor, single sign-on, sessions. Setting up the second factor
  ("Einrichten") and linking an account for single sign-on ("Konto verknüpfen") first ask for the
  current password in a `PasswordDialog`: a `FormDialog` with the one field "Aktuelles Passwort",
  why as its description, the step's name on its button. The API's answer shows under the
  field; the password goes once the dialog closes, after the step as after "Abbrechen", and the
  next time the field is empty. So does a code the second
  factor asks for.
- **Benachrichtigungen:** this device, when, the locked screen, the devices ([App](#app)).
- **API-Tokens:** on iPhone, iPad and Mac first the shortcut ([App](#app)), then the tokens.
  A token's row: its name opens its dialog (the row's `after:absolute` link), below it last use
  and expiry, the badge of its preset ("Lesen", "Lesen und Schreiben", "Nur hochladen") or "Eigene
  Rechte: n", a `ChevronRight`; nothing else in the row. Its dialog (`EditorShell` without
  `action`, `md`, the token's name as title, that a token does not change as description) shows
  created, used and expiry, then its rights in the arrangement of choosing them, each a `Check`
  (`primary`) or a `Minus` (muted) with its word, the rights of roles and, for an admin, the
  admin rights apart;
  "Widerrufen" deletes it (`ondelete`, `deleteLabel`). A new token takes a preset or "Eigene
  Rechte" in its `Select`; with the latter one `fieldset` per area follows, its name as the legend
  and a `Choice` per right beside each other ("Lesen", "Ändern"; the documents also "Nur zählen"
  and "Hochladen"), then apart "Rechte von Rollen", the rights of roles the user holds, and for
  an admin the admin rights, one `Choice` each, with the line that they count only while the
  user holds them (`.knowledge/plans/token-rights.md`).
- **Kennungen bei Kontakten:** the identifiers at contacts, grouped by contact ("Lists").

A tab with a form saves only its own part, and guards it ("Saving and leaving").

The account dialog of the user management has the same parts for one account, a `Segmented`
under its title: Konto (roles, active, password, second factor, single sign-on, delete) · Profil ·
Kennungen bei Kontakten, the last with its count. Each part keeps what was typed while another
shows. Its frame is `EditorShell` without an action of its own, so on a phone it takes the whole
screen like every editor. Its "Rollen" are chips that save at once: "Admin" (`ShieldCheck`) and
each role, each with its ✕, then "+ Rolle" (`add`), a menu of the roles left, what each gives
below its name. The roles the identity provider gives have no ✕ and the badge "vom
Identitätsanbieter"; a line below says what follows from the roles. "Deaktivieren" asks first: it
signs the person out everywhere, and the mail and folder rules that take something for them stay
paused after "Aktivieren" too. At the own account the ✕ of "Admin" asks as well, for only another
admin gives either back; then the app goes on without them, to the start page or to the sign-in
page. The own password, second factor and link to the identity provider are left to the settings.

The page "Nutzer" has a `TabBar` Nutzer · Rollen (`?tab=roles`) with their counts; the button
in the head makes what the tab shows ("Neuer Nutzer", "Neue Rolle"). A user's line names
"Admin", their roles, or "Nutzer". The roles are cards in a column ("Lists"): first "Admin",
built in (`ShieldCheck`, the badge "eingebaut" with `Lock`, no editor), then each role with what
it gives in one line ("Kontakte und Typen pflegen · Felder anlegen · Eingang") and its members;
below them what a user without a role does. A role's dialog (`RoleDialog`, `EditorShell`)
holds its name; under "Stammdaten" a row per kind with a `Segmented` Nichts · Anlegen · Pflegen;
under "Betrieb" a `SwitchRow` per right; the members (`MultiPicker`; those the identity provider
gives as chips without ✕, with the line that they change there); and an `Alert` (`Lock`) of what
admins alone may. Deleting is in the footer.

### Inbox

The inbox stands in groups by what is to be done, as `GET /inbox` lists
them (`group`, in its order): "Eingreifen"; the questions of a yellow document in the order of
the document's details ("Dokumentdatum prüfen", "Kontakt prüfen", "Thema prüfen", "Dokumenttyp
prüfen", "Felder prüfen", "Space prüfen", then "Titel prüfen", "Von einer Regel zur Prüfung
vorgelegt", "Weiteres prüfen"); "In Verarbeitung"; "Neu". A document with several questions
stands in each of their groups until a person decided; the Beam and the stepper go through
each document once.

- **Titles:** each group starts with a `GroupTitle` (sticky below the header, as in the
  documents list): the lane's icon and tone (`TriangleAlert` yellow, `OctagonX` red, the dot in
  `brand` for "Neu", `Clock` plain for "In Verarbeitung"; `GroupTitle` draws them by its `tone`,
  the icons those of `LaneBadge`), the words, and the count of the group
  (`groups` of `GET /inbox/summary`). Titles stand in "Alle" and "Prüfen"; a tab of one group
  ("Neu", "Eingreifen", "In Verarbeitung") needs none, and "Erledigt" is not grouped.
- **Rows** are `InboxRow`, a `DocumentRow` (preview, title, contact, type and date,
  the `TagChips` on a line of their own). What the document waits for is said in words without
  the field the title names already ("Die Signale sind uneins: „Bescheid“ oder „Rechnung“";
  under "Felder prüfen" each field with its name): on a desktop at the end of the row
  (`text-sm`, muted, two lines at most as `CutText`), the `LaneBadge` beside it at the outer
  right; on a phone as a line under the tags, without a `LaneBadge`. Where the list stands without
  titles (a tab of one group), the phone keeps the badge. A green document a rule put up for
  review outside processing stands under "Von einer Regel zur Prüfung vorgelegt" with its green
  `LaneBadge` and the rule's reason; its form shows the reasons in an `Alert`,
  each with the rule, its version and since when, and "Bestätigen" there confirms it as it is.
- **Nothing is decided in the list:** no candidates to pick, no confirming many at once; the
  row opens the document. "Als gesehen markieren" stays.
- **Processing many again:** "Prüfen" and "Eingreifen" have the selection mode of the documents
  list ("Choosing many"): "Auswählen" (on a phone its icon) at the end of the row of tabs, and
  `InboxBulkBar` with "Neu verarbeiten …" as its one action. A document in several groups is
  marked in each and counts once. The chooser offers "Geladene auswählen", "Keine auswählen", and
  "Alle 137 unter „Prüfen“ auswählen" while more stand under the tab than are loaded, or more are
  loaded than one action takes by id. A document that leaves the tab is let go of; what is chosen
  while an action runs stays when it ends. Another tab ends the mode.

### Computed fields

A field Lekto computes from a template is marked "berechnet" wherever it is named beside fields that
are set (`ComputedBadge`: `Badge` `note` with `Braces`): its label in the document's form, its row
in the template editor. In the form its value stands locked (`ComputedField`: the look of a disabled
input with `Lock` at its end, no description); a click opens a popover (on a phone a `PhoneSheet`,
both `PickerShell`) with its template, the values it read, when and why Lekto last computed it (from
the document's log, for those who may read it) and, for who maintains the fields (`manage:fields`),
"Feld bearbeiten". A choice of fields to set (a rule's "Feld setzen", "Feld setzen" for many) leaves
them out and names them in one line ("Ohne „Netto“: Lekto rechnet sie aus ihrem Template.").

### What the signals propose

An open field of a document (its card in "Angaben") lists what the signals proposed
(`CandidateList`), best first, each with what the signals said (`CandidateSources`). A value
that exists is a link: a click takes it into the field. A name the language model read that
Lekto does not know yet (a contact or a document type, `new_name` of the check) is, for who
may create its kind, the offer "„Muster Verkehrsbetriebe“ anlegen …" with a `Plus`, in the same link style: it
opens the dialog of its kind over the document with the name filled in
(`masterDataDialogs.create`, as `CreateOffer` in a picker), and what the dialog makes is chosen
in the field, as a click on a candidate; the document is confirmed as always. Closing the
dialog without making changes nothing. The check's name stands among the candidates also where
they do not list it, once.

Who edits the document but may not create the kind (a document tag too) gets the offer
"„Muster Verkehrsbetriebe“ vorschlagen …" with `Send` in its place, in the same link style; a
picker's search offers the same where nothing is found (`CreateOffer` with `proposes`). It
opens "Kontakt vorschlagen" (`ProposeDialog`, `sm`): the name filled in, to be changed, and
what happens to it. The candidate then says where its proposal stands (`ProposalState`): a
`note` badge with `Clock` "vorgeschlagen" and under it, in `text-xs` muted, "Von Dir am
18.12.2026 · wartet, bis jemand ihn anlegt; dann steht er hier im Feld." (or who proposed it);
rejected, a `red` badge "verworfen", who rejected it and when, and the note in a box
(`rounded-lg bg-muted`), or "ohne Notiz". A proposal of the document that is no candidate (made
from a picker) stands below the candidates in the same form. While one is open, a line below
says that confirming need not wait ("Bestätigen geht schon jetzt: …"). Made from a proposal,
the name is a candidate like any other, with "Angelegt von Sam Beispiel aus Deinem Vorschlag"
under it. Who may neither create nor edit sees the name with "neu".

A proposed name that is a contact or type by now (made from the offer, or elsewhere since; names
compared regardless of case and surrounding spaces, as the API compares them) is that one in the
card, for everybody: a link like any candidate, no offer to make or propose it again, no "neu".
The reason that called it new ("„…“ ist kein Kontakt …", "ein neuer Typ
„…“ wird vorgeschlagen") reads "„Muster Verkehrsbetriebe“ ist jetzt ein Kontakt" (or "… ein
Dokumenttyp") instead.

The candidate the field holds now (taken from the list, made from the offer, chosen in the select or
the check's own value) has the chosen look of a list row (`bg-panel`, `border-primary`; the others a
transparent border) and says so with `Check` and "ausgewählt" in `brand` after
its name: it is what the select below holds and what confirming saves.

### Closed tags

A document tag can be closed: a season or a project that is over ("Steuer
2025"). It stays on its documents, in the search and in the rules, but Lekto no longer proposes
it, and the UI hides it everywhere but in the document view and the master data. A tag below a
closed one counts as closed.

- **Hidden:** in the chips of cards and rows (in its place stands its nearest ancestor that is
  neither hidden nor closed, as for a tag not shown on documents; nothing without one), in every
  choice to set a tag or a parent (`TagPicker` does not offer it; a search that finds only
  closed tags says so in a line), in filters, facets and the lens editor. One the filters choose
  or leave out stays in their dialog, to take it off.
- **Document view:** the document's closed tags stand after its open ones, as `TagChip` with
  `closed`: the `muted` ground and text, a hairline in `border`, its icon kept, none of its
  colour; the tooltip names its path and "abgeschlossen". It can be removed, not added again.
- **Master data:** in the tree of the Tags tab at its place, its chip the closed `TagChip`, a
  `Badge` `muted` "Abgeschlossen" beside it and, on a desktop, "seit" with the day after the badge
  for a tag closed itself: muted text in the row, as its other notes ("3 darunter"), not a line
  of its own; the count of its documents stays the link to the documents
  list filtered by it. The tag dialog closes and opens it with the switch
  "Abgeschlossen" (document tags only), saved with "Speichern"; while it is closed, the switch
  "Nur von Hand" stands disabled, its line the reason. A tag closed with the tag above it shows
  the switch "Abgeschlossen" on and disabled, its line "Mit dem Tag darüber abgeschlossen.":
  it opens with that tag or under another parent, unless it was closed
  itself as well, and the switch follows the parent chosen in the dialog.

### System page

The page "System" shows its tabs in this order: Jobs · Automatisierung · Klassifikator ·
Suchindex · Eingangskanäle · Konfiguration (the last two for who keeps the intake,
`manage:intake`, and who manages the system, `manage:system`; see below); without
`?tab=` it shows the jobs. The maintenance, the actions that catch up over the existing documents
("Fakten neu lesen", "Bezüge neu suchen", "Seitenbilder nachholen", "Logos holen", in this
order), is no tab: beside the kinds of the jobs who manages the system opens "Wartung" (`outline`, `Wrench`), a
dialog (`lg`) with the rows (the name with its `InfoTip`, how many jobs wait, "Einreihen", which
asks first in a `ConfirmDialog` over it), on a phone a `PhoneSheet` (`fit`). While Lekto does not
fetch logos, "Logos holen" says why instead of the count, its button disabled. Others see no button.

While a newer Lekto is out (`GET /version`, `update_available`), an admin sees above the tabs an
`Alert` `note` (`role="status"`): "Lekto 0.16.0 ist da", below it the running version, the day it
was published and when Lekto last looked, and "Release Notes" (`outline`, `sm`, `ExternalLink`)
that opens the release's page in a new tab. It cannot be closed: it goes once the new version
runs. Other users see nothing of it.

The tabs Automatisierung and Klassifikator count every decision, or only those made in Lekto
or only those over an API token: the choice
"Entschieden" (`DecidedViaChoice`), its label in `text-meta` `muted-foreground` before a
`Segmented` (`sm`) Alle · In Lekto · Über Token. In Automatisierung it stands in the bar above the
numbers beside the channels and the period and counts for all of them; in Klassifikator it stands
under the title of the hit rates per signal and counts for those alone. Each tab opens with
"Alle"; the choice is not kept in the address. Where the numbers of a choice fail to load,
Automatisierung says so above those it read before ("States"); Klassifikator goes back to the
choice whose hit rates it shows, with a toast. Its hit rates load on their own: where they fail,
their card says so, and the model above stands.

The tab Konfiguration only reads. At its top a `<dl>` of the configuration file (`font-mono`),
the API and the worker (host and version, when the worker reported; "Noch nicht gemeldet"
without it): a column of labels on the phone, one line on a desktop. While the worker differs, a
card "Beim Worker anders" with a `yellow` badge of the count: a row each, the name over API and
worker side by side on the phone, three columns on a desktop, the worker's value in
`lane-yellow-foreground`, each value with the badge of its source. Then a `Segmented` Gesetzt ·
Alle with counts beside a `SearchField`
(name, variable or value), and one card. While the search holds text, the card shows its
matches among all settings as "Alle" does, whichever view is chosen; emptied, the chosen view is
back. "Gesetzt" (the start) groups the settings set by their source, Umgebung first, then Datei:
the head on a band of `bg-muted/60` with the source's `Badge` (the file's path beside it in
`font-mono`), its count and a hint; the rows carry no badge of their own. It ends with how many stand on their default
and "Alle zeigen" (`outline`, `sm`). "Alle" shows every
section under its title (the key in `font-mono`, "ohne Abschnitt" first), below it which service
reads it where all agree and how many are set, the head on a band of `bg-muted/60`; above them
the sections as `Chip`s with `pressed`
and their counts, a yellow `AlertDot` where the worker differs: none chosen shows all, each one
chosen narrows to it. A row is an item of a list, no table: on the phone the name (with dots,
`storage.s3.bucket`) over its value and its note, on a desktop three columns. The value is `font-mono`, muted where it stands on its
default or is not set; a secret set is `********` ("gesetzt" to a screen reader), else "nicht
gesetzt". The note (`text-xs`, muted, its parts side by side with a gap, no dots) names the
source under "Alle" as a `Badge` (Umgebung `primary`, Datei `note`, Standard `muted`; none
where an empty default gives no value), the file of a secret ("aus <Pfad>") or the badge Standard
with the default in `font-mono` beside it where the value departs from it (in both views), and the service where those of
a section differ. A setting only the worker reads shows
the worker's value once it reported (`leading`), and counts under "Gesetzt" by it. Where the
worker differs, a line "Worker: <Wert> · <Quelle>" in `lane-yellow-foreground` follows ("API:
<Wert> · <Quelle>" where the row shows the worker's value). Below the card, muted: that it
only reads, how a setting is named as a variable and in the file, and a link to the reference of
the configuration.

### Processing tab

From `lg` on the steps of a run stand as four columns, one per phase; the box of the runs stands
beside them from `xl` on and above them between `lg` and `xl`. A step card narrower than
15.5rem inside (`@container`) puts its state and
time below its name: the name keeps the width and breaks only between words or with a hyphen,
never letter by letter (`tests/e2e/layout.spec.ts` checks it). Below `lg` the steps run down a
line.

### Intake channels

The page "System" has a tab "Eingangskanäle" for who keeps the intake (`manage:intake`: admins
and a role); other users do not see it. It holds one section per kind of channel, Mail and Ordner, both `ChannelSection`: its
title with an `InfoTip`, "Neues Postfach" or "Neuer Ordner" (`default`) at its end, then the
channels as cards in a column (see [Lists](#lists)). A mailbox and a folder are the same parts
with words of their own: the row, the head of the page (`ChannelHead`), the state of the runs
(`ChannelStatus`), the lines under the name (`ChannelLines`), what stands over the log
(`ChannelLogBar`), the rules (`ChannelRulesList`) and their dry run (`ChannelDryRun`).

- **The row of a mailbox:** its name opens its page (the whole row is the
  link, the switch and the pencil above it), beside it the
  state of its fetches as a `Badge`: "Abruf in Ordnung" (`green`, `CircleCheck`), "Abruf gestört"
  (`red`, `OctagonX`), "Noch nicht abgerufen" (`muted`, no icon) or, where nobody signed in at the
  provider yet, "Noch nicht angemeldet" (`yellow`). Below: server · folders ·
  interval · the last fetch · counts, and the reason of a failure as a line in `destructive`; a
  mail left out because it was too large (beyond `api.max_upload_size` with its Base64) as a
  line in `lane-yellow-foreground`: "Ausgelassen am …: Die Mail „…“ hat … MB …". When Lekto set
  the fallback to nothing because its person was deleted or deactivated, the reason stands
  first in the same yellow, until the fallback is chosen anew. A mailbox without an active rule
  or a fallback that keeps as many waiting mails as it can says so in the same yellow
  ("Angehalten: …") until a rule is active.
  Trailing: the `Switch` (Aktiv / Pausiert, no badge for it) and the `EditButton`, which opens
  the dialog. The lines under the name are `ChannelLines`, the same in the head of its page.
- **The page of a mailbox** (`/system/mailboxes/<id>`), built as the page of a webhook: `PageHeader`
  with the name, back to "Eingangskanäle", the state of its fetches (`StatusBadge`, "Pausiert"
  `muted` when paused) and `ChannelLines` below; actions "Bearbeiten" (`outline`, `Pencil`: the
  dialog), "Jetzt abrufen" (`outline`, `RefreshCw`, not while paused or not signed in) and delete (`IconButton`,
  `ConfirmDialog`). When mails without a rule now match an active rule, an `Alert` (`note`) says how
  many and which rules take them at the next fetch, with "Jetzt abrufen" (`sm`). Above the log a
  `Segmented` with counts (Alle, Übernommen, Ohne Regel, Ausgelassen, Fehlgeschlagen, Schon bekannt)
  and a `Select` of the mailbox's rules; the card "Verarbeitung" (its `InfoTip` says that only the
  latest 500 mails wait for a rule) holds the table: Abgerufen · Mail (subject, sender below; a
  record that let go of its head says so) · Ordner · Ergebnis (a `Badge`: Übernommen `green`, Ohne
  Regel and Schon bekannt `muted`, Ausgelassen `yellow`, Fehlgeschlagen `red`; below in `xs`: the
  rule or the fallback, "nichts übernommen", "nachträglich am …", the reason, "nicht mehr im
  Ordner", and in `lane-yellow-foreground` the rule that takes a waiting mail at the next fetch) ·
  Dokumente (their count, a link that opens them in the Beam; those the viewer may not read as "+n
  nicht sichtbar") · Auf dem Server (the steps done; a refused one in `lane-yellow-foreground` with
  the server's reason). Pages as the deliveries'. Live: the end of each fetch of the mailbox
  (`mailbox.fetched`, for who keeps the intake) loads its head, the note and the shown page of the log anew, as
  does the list of the intake channels; after a break of the event stream both load anew, and so
  does the page of a webhook.
- **The dialog** (`EditorShell`, `lg`, one height) has two parts under its title, a `Segmented`
  "Verbindung · Abruf"; one save stores both.
  - **Verbindung:** two columns throughout. Name and "Anmeldung" (`Select`: Passwort, Google,
    Microsoft, Eigener Anbieter (OAuth)); server beside port and encryption, which Google and
    Microsoft bring themselves; user and password. With a provider: user beside the tenant
    (Microsoft) or the permissions (own provider, above them its two addresses; Google has the user
    alone), client ID and client secret, and "Rücksprungadresse" over the full width to copy
    (`SecretField`). A stored password or secret is never shown; empty keeps it (placeholder
    "Gespeichert", said by the `HintLabel`).
    On top, for a mailbox stored with the provider the form shows: "Angemeldet" (`green`) with its
    day and "Neu anmelden" (`outline`, `sm`, `LogIn`) at the end, "Noch nicht angemeldet"
    (`yellow`), or "Neu anmelden" (`red`) with the reason in `destructive`. The submit says where
    it leads: "Anlegen und bei Microsoft anmelden", "Speichern und anmelden", "Speichern und neu
    anmelden" where the access no longer counts, else "Anlegen" or "Speichern"; on the phone
    "Anmelden". The provider sends the browser back to "Eingangskanäle", with a toast or an `Alert`
    (`caution`) with the reason. "Neu anmelden" stores what was typed first; whoever comes back
    without having signed in finds the dialog as it opens. Without `LEKTO_PUBLIC_URL` an `Alert` stands in place of the
    address, and the submit only saves.
    "Verbindung testen" (`outline`) with what it found in a
    line beside it (`role="status"`; a change of server, port, encryption, user or password
    empties it, and a late answer for the old connection is dropped), and in `muted-foreground` when the server stores no
    keywords of Lekto's own ("Eigene Schlagwörter speichert dieser Server nicht."). A stored mailbox that is not paused has "Jetzt abrufen"
    (`outline`, `RefreshCw`) beside the test; a toast says the fetch is asked for. Both are missing
    until someone signed in.
  - **Abruf:** the folders as a `MultiPicker` of what the test found and what is chosen, at
    most 20 as the API takes them: with 20 chosen, the other boxes are off and a line under the
    chips says "Höchstens 20 Ordner." (`muted-foreground`, `text-xs`); then
    two rows of two: how often ("Wie oft", `Select`) and what a mail without a rule brings in
    (`Select`: "Nichts übernehmen" or "Alles für" a person); which mails and the type of the mail
    text (`SearchSelect`). Which mails is one `Select`: "Ab Einrichtung
    (<day>)" ("Ab heute" for a new mailbox), "Ab einem Datum …" with a `DateInput` under it, "Alle
    ungelesenen, egal wie alt" or "Alle, egal wie alt und ob gelesen"; what each means is in its
    `HintLabel`, no line under it.
  - A new mailbox opens at "Verbindung" and goes on to "Abruf" once a test found the folders.
    Deleting is in the footer.
- **The row of a folder** is the row of a mailbox: "Einlesen in Ordnung", "Einlesen gestört",
  "Noch nicht eingelesen"; below: path · with or without subfolders · interval · the last run ·
  counts · what becomes of a taken file ("danach löschen", "danach nach done/"), the reason of a
  failure in `destructive`, and in `lane-yellow-foreground` why Lekto set the fallback to
  nothing (as a mailbox's) and the latest file Lekto could not take, delete or move.
- **The page of a folder** (`/system/folders/<id>`) is the page of a mailbox with "Jetzt
  einlesen"; the `Segmented` has Alle, Übernommen, Ohne Regel, Schon bekannt, Fehlgeschlagen; the
  table: Eingelesen · Datei (its name; the subfolder below in `font-mono`) · Ergebnis (as a mail's,
  "als „…“" for a file Lekto knew) · Dokument (its title, a link into the Beam; "nicht sichtbar") ·
  Datei danach ("gelöscht", "nach done/…", "liegt noch im Ordner", "nicht mehr da"; in
  `lane-yellow-foreground` while deleting or moving it fails). Live: `intake_folder.scanned`.
- **The dialog of a folder** (`EditorShell`, `lg`, one height) has two parts, "Ordner ·
  Einlesen". **Ordner:** name; "Pfad im Container" (`font-mono`, `/inbox` as placeholder); "Nach
  dem Übernehmen" (`Select`: Löschen, Verschieben) with "Ziel" beside it when moving; "Fehlerhafte
  Dateien nach"; "Ordner prüfen" (`outline`, `FolderSearch`) with a line per path
  (`role="status"`: the path in `font-mono`, what Lekto may do there in `lane-green-foreground`,
  or in `destructive` what it lacks) and "Jetzt einlesen" beside it for a stored folder that is
  not paused. **Einlesen:** "Unterordner mit einlesen" (`SwitchRow`), "Wie oft" and "Ohne
  passende Regel" as a mailbox has them. Every explanation stands behind the `HintLabel`.
- **The origin of a document**: a document a mail brought shows the card "Herkunft" in
  its facts pane, above "Bezüge": label and value rows as the file information has them
  (Kanal, Postfach, Regel or "Ohne Regel (Rückfall des Postfachs)", Von, An, CC, Betreff,
  Wichtigkeit when high or low, Schlagwörter, Markierung with its colour, Empfangen,
  Weitergeleitet von, Anhang), only those with a value; one from an intake folder: Kanal,
  Ordner, Regel or "Ohne Regel (Rückfall des Ordners)", Unterordner, Dateiname, Eingelesen.
  Other documents show no card.
  A relation of the documents of one mail says "aus derselben Mail" with the subject.

- **Mail rules and folder rules** (no special case beside the document rules): the
  page "Regeln" has for who keeps the intake a `Segmented` "Dokumente | Mails | Ordner" with counts above its
  list (`?kind=mail`, `?kind=folder`); others see the document rules alone. Both kinds of channel
  are one `ChannelRulesList`; a folder's are those of a mailbox in its words ("Ordner „…“",
  "Ordner ansehen", "Am Ordner ändern"). Mails: one section per mailbox, its title
  "Postfach „…“" with "Postfach ansehen" (a text link to the mailbox's page,
  `/system/mailboxes/<id>`) and "Neue Regel" (`outline`, `sm`: a mail rule for this
  mailbox) at its end, its rules as cards in a column in the order they are
  asked (the name opens the rule's page; below it priority · conditions → what it does; a paused
  one says why), and under them the mailbox's fallback with "Am Postfach ändern". The page's
  "Neue Regel" makes a mail rule for the first mailbox. A row of a rule, the head of its page and
  the group of a dry run are the same parts for both kinds (`RuleListRow`, `RuleHeader`,
  `DryRunGroup`). A mail rule goes the document rules' way: its page (the
  switch, "Bearbeiten", "Probelauf", delete in the head; mailbox and priority below; the rule to
  read as `RuleView` shows one), its editor (`…/edit`), saving switched off ("Speichern und
  Probelauf") into its dry run (`…/apply?saved=1`), which switches it on. A folder rule goes the
  same way below `/rules/folder/`.
- **One set of parts and words for every rule:** the conditions are the same tree for every
  kind: `ConditionGroup` with its "Verknüpfung" (`ModeSelect`: "Alle treffen
  zu", "Mindestens eine trifft zu"), "Umkehren (nicht)", subgroups ("Gruppe hinzufügen") and the
  same limits; the kind gives only a condition's row. A rule's page reads them with
  `ConditionTree` ("Alle davon", "Keine davon"), a line of a list with "und", "oder" and
  "nicht (…)". A mail rule's empty root says it takes every mail. The rows of conditions and actions
  (`RuleRow`: a label for an action, the fields, up and down where the order counts, the bin),
  the comparisons ("ist", "enthält", "beginnt mit", "endet auf"), "Bedingung hinzufügen",
  "Aktion hinzufügen", "In Space ablegen", the priority's line. A mail rule's editor has the
  mailbox (`RuleChannelSelect`: chosen for a new rule, off in a stored one, which keeps it);
  "Übernehmen" and "Für" always, "In Space ablegen" and "Typ des Mailtexts" added with "Aktion
  hinzufügen"; "Für" and "In Space ablegen" are `RuleTakerRows`, the same in a folder rule's
  editor, which has the folder (`RuleChannelSelect`), the conditions on a file (Unterordner,
  Dateiname, Dateityp: PDF, Bild, Mail; `folder-fields.ts`), "Für" always and "In Space ablegen"
  added. Below them the steps on the mail on the server,
  added under the label "Mail danach" of the same menu, one row each named
  by its step: "Als gelesen markieren", "Als ungelesen markieren", "Markierung setzen" (a colour,
  `Select`), "Markierung entfernen", "Schlagwort hinzufügen" / "entfernen" (as a keyword
  condition), then at most one "Verschieben nach" (a folder) or "In den Papierkorb", always last
  and without up and down; a line under them says Lekto goes through them in order. A step the
  server refused shows at the mailbox as a line in `lane-yellow-foreground` ("Am …: … ging
  nicht"), as a mail left out does. A rule is switched on and off by `RuleSwitch` ("… aktivieren",
  "… pausieren") through `lib/rules/switch.ts`, which also switches a mailbox and a webhook (in
  their rows and the head of their page; their forms have no field for it): a toast says what
  happened ("Regel aktiviert.", "Postfach pausiert.", "Webhook pausiert."; the dry run of a mail rule says what it
  takes at the next fetch). Words of their own only where the thing differs (a mail's fields,
  what a mail rule takes).
- **A mail's fields**, the same in mail rules and as "Mail: …" in document
  rules: Absender, "Empfänger (An/CC)", An, CC, Betreff (texts: "endet auf", "enthält",
  "ist", "beginnt mit"); Ordner, Anhänge (mail rules); Wichtigkeit ("ist" hoch / normal /
  niedrig, a `Select`); Schlagwörter (the mail's IMAP keywords, worded as tags: "enthalten",
  "vorhanden", "fehlen"; a `SearchSelect` of the keywords the mailboxes' folders know, a typed
  one offered as "„…“ verwenden"); Markierung ("ist gesetzt", "fehlt", "ist" one of Apple Mail's
  colours: Rot, Orange, Gelb, Grün, Blau, Lila, Grau). Words of `mail-traits.ts`.
- **A rule's dry run is one page for every kind** (`DryRunGroup`; `ChannelDryRun` for the rules
  of a channel): the head with the rule's switch
  and a hint, the bar (`SelectionBar`), groups as cards whose head says once what the rule does,
  rows below, yellow groups last for what the rule cannot do alone. A mail rule's dry run reads the
  mailbox's latest 50 mails and every mail no rule has taken yet as Lekto recorded them and changes
  nothing: first the group of mails it takes at the next fetch ("beim nächsten Abruf: noch keine
  Regel hat sie übernommen"), then the group of those already dealt with it would have taken ("schon
  verarbeitet"), both with its actions in the head (rows: subject; sender · arrival · folder ·
  attachments), then a yellow group per rule of higher priority that takes some of them first
  ("Vorher: …"); the bar counts them ("12 von 50 Mails · 3 davon beim nächsten Abruf") and switches
  the rule on ("Aktivieren"), which brings the mailbox's fetch forward, and a toast says how many
  waiting mails it takes. A folder rule's reads the folder's latest files in the same groups
  ("beim nächsten Einlesen"; rows: the file's name; subfolder · read · type).
- **Mail and folder conditions in document rules**: the subject choice of a condition offers
  each source once, "Mail" and "Ordner"; a second `Select` beside it, where "Feld" has its field
  and "Fakt" its kind, chooses the part: "Postfach" (for who keeps the intake) and a mail's
  fields (see "A mail's fields"), "Absender" first; "Eingangsordner" (for who keeps the intake),
  "Unterordner" (first) and
  "Dateiname". A rule's text keeps "Mail: Absender …", "Ordner: Unterordner …"; a document no
  mail brought matches no mail condition (but "Mail: Postfach" "fehlt"), nor does one taken
  before Lekto kept a mail's importance and marks; one from no folder matches no folder
  condition. A path "passt auf Muster" (`*` within a level, `**` over levels, `?`; no case, no
  "Groß-/Kleinschreibung beachten"), its `InfoTip` beside the value, in a folder rule as well.

### Navigation between list and detail

- A list's state (lens, filters, sort, layout) lives in its URL, its words in the history entry
  (see "No plain data in addresses"). A URL without a sort shows the one chosen last; its entry
  keeps the one it showed, so that "back" finds it as it was. A detail page reached from a list
  carries that URL and entry back (`from`), and its `BackLink` returns there. The inbox's
  previous/next works the same way.
- **The remembered filters** of the document list apply when it is opened without filters, words or
  a lens: by the menu, a shortcut, a bookmark. They stand in the URL before the first documents are
  read. Whoever comes back to a list (the back button, the way back from a document) finds it as it
  was, the whole list too. A lens opened by its link shows its documents once its words and its
  layout are known.
- **Previous/next from the document list**: a document opened from the list
  (a double click, or "Dokument öffnen" in the Beam; `?from=list`) shows the `Stepper` "Dokument 4 von 33 ‹ ›"
  with previous/next in its head, as one from the inbox shows its place there: the list's own
  documents in its order (filters, lens, sort, words; `lib/list-places.ts`). Every document the
  list held keeps its place while one steps through it (a tag of the filter removed): next goes
  on from it, and previous comes back to it, until the list is shown again. One deleted meanwhile
  leaves at once (its event, without reading the list anew); one found gone when opened shows
  the stepper still and is left out once one steps on. In the inbox only the open document keeps
  its place: another that leaves the inbox (confirmed, filed, moved, deleted, by anyone) leaves
  the stepper at once, a new one once one steps on from it (opening it was seeing it).
  Both are read once, as ids alone (`GET /documents/order`, `GET /inbox/order`), and kept while
  one steps on: nothing is read for a step. Events read them anew, a search only those of the
  open document. One steps through the first 1,000, and the number says how many there are
  ("Dokument 4 von 5.000"); of a search through the first 200 hits, which are its number
  (`StepPlaces` in `lib/step-places.svelte.ts`, `DocumentPlace`). Saving
  stays on the document. Without the list in this tab (after a reload) it shows neither. Only
  the document list; other lists open the Beam, which pages through them itself. The row of the
  way back and the stepper never breaks: the way back is cut where it is too
  long, and on a phone the stepper says only "4 von 33".
- Detail pages of the same kind offer the same actions in the same place: header actions (edit,
  primary action). A single destructive action stands there as an `IconButton` (rule, webhook);
  where there are more actions, a "…" menu holds the rest (delete last, in `destructive`).
- `return-to.svelte.ts` keeps the list's URL and words for the way back, and where one stood.
- **Back at the place** (`lib/list-place.svelte.ts`): from a document, the back button and the
  link of the way back both lead to the documents list or the inbox where one stood in it, the
  inbox with as many documents as "Mehr laden" had brought. The page goes to its place
  itself, once the list stands (the back button: the
  page's `snapshot`; the link: `page.state.place`), and puts the focus on the document one comes
  from, so that J goes on from it (`returnTo.rememberDocument`, `focusLeft`); where it left the
  list, on the nearest after it in the list's order as the document knew it, else the nearest
  before it. Opened any other way a list starts at its top.
- **After a jump** (the Beam's "Dokument öffnen", later a dialog's link): the new history entry
  names where it came from (`way-back.ts`, `page.state.from`). The document's `BackLink` then
  reads "Zurück zu {place}" and goes back in the history, one step, as the back button does: to
  the place as it was, its dialog open. The Beam leaves its own history entry before the jump
  (`leaveBeam`), so link and back button both return without the Beam; a
  Beam a reload restored is the place's own entry, and the jump goes on top of it. Leaving a
  document (deleted, handed over) takes the same way. No jump to another page replaces the entry
  something opened in over the page: the way back would change the address and nothing else.

### Master data tabs

Every tab of the master data stands in one order: the `TabBar`, the search
of the tab (`SearchField`), the tab's filter row where it has one, then its list. Nothing stands
between them: an explanation is an info button (`InfoHint`) in the filter row, never a paragraph
above the list.

The contacts and the types sort beside their search: a `SortMenu` ("Name
A–Z", the API's order, or "Meiste Dokumente"; on a phone its icon), in the link (`?sort=`) and
remembered per list in the browser (`master-pages.ts`). The fields keep their order (below) and
offer no sort.

| Tab        | Filter row                                                                                                  |
| ---------- | ----------------------------------------------------------------------------------------------------------- |
| Kontakte   | the chip of the group or topic a link from the Tags tab names (removable)                                   |
| Typen      | the chip of the group a link from the Tags tab names (removable)                                            |
| Tags       | a `Segmented` of the kinds with counts                                                                      |
| Felder     | a `Segmented` of the data types with counts and its `InfoHint` (what a filled and an outlined type mean)    |
| Kennungen  | a `Segmented` of the sources with counts and its `InfoHint`; the kind (`Select`), "Empfohlene übernehmen"   |
| Vorschläge | a `Segmented` of the kinds the user creates with counts and its `InfoHint`, where they create more than one |

The lists are rows in one card (`MasterRow`), the tags one card per kind; the open identifiers
and the proposals a table on a desktop (see [Lists](#lists)). Their rows on a phone are
`MasterRow`s or built as they are.

**Proposals** ("Vorschläge", for who may create a kind; the tab's name with the number open): a
row per name, the latest first: the name, its kind, who proposed it and when, the first
document they may read (`BeamTitle`) and how many more ("1 weiteres, nicht in Deinen Spaces").
"Anlegen …" (`outline`, `Plus`) opens the dialog of the kind with the name; once made, Lekto
sets it in the documents. "Verwerfen" (`ghost`) asks for a note to who proposed it
(`RejectProposalDialog`, destructive, a counter to 500). On a phone a row holds the name, "Kontakt
· Kim Beispiel · 2 Dokumente" and the two buttons sharing its width. A line below the list
says what "Anlegen …" does.

**Pages**: the contacts, the types and the fields show a page at a time
(`MasterPages`): 25 rows, `Pagination` below with 25, 50 and 100 (remembered per list), the page
in the link (`?page=`). The lists load whole, so the search, a filter and the sort go over
all of them; a new search, filter or sort starts on the first page. The tags (trees, a card per kind)
keep showing whole; the open identifiers page on their own.

**A contact's row, a type's and a field's** are built alike, `MasterItemRow` (`MasterRow` with
`columns`):

- At the start an avatar, round: `ContactAvatar` (logo or initials) or `TypeAvatar` (the type's
  icon in `text-brand` on `bg-panel`, the ground of the initials; without an icon `Shapes`,
  muted). A type's icon stands in no other tile. A field has the tile of its data type
  (`FieldTypeTile`, a small tile, `rounded-lg`): the type's icon in its colour of the tags'
  palette (`field-type-look.ts`), its name as tooltip. The filter of the data types shows the
  same icons.
- The name, under it what the item is in one line, cut where it is too long: a contact's other
  spelling ("auch „Markt-Apotheke“"), a type's description, what belongs in a field (its
  description, else its choices).
- What else it holds, in one form: "2 Kennungen · 1 Thema"; "3 Felder, 1 Pflicht · Titelmuster ·
  Bezugsziel" (the title pattern in full as its tooltip); "Position 5 · von Hand" (a position
  other than 0; "aus Template" for a field Lekto computes).
- On a desktop (`lg`) the groups (two chips, then "+n") and what else it holds stand in columns
  of their own, the usage in a column of one width. A field has its types where the others have
  their groups: a `Chip` `sm` each with the type's icon, `neutral` where the field is required,
  `outline` where it is optional (said in words to a screen reader), the types with the most
  documents first; a field of every type one chip "Alle Typen".
  Narrower the groups and the rest follow in the line under the name, the chips never squeezed
  by the text.
- On a phone the name may take two lines; under it the first group, "+n" and what the item is.
  What else it holds is in its editor.
- Every row is as high as one of two lines, whether it has a second or not: 64 px on a desktop,
  68 px narrower, 72 px on a phone.

Fields stand in one order everywhere: by their position, the same by name, as
`GET /fields` lists them. The field dialog sets the position ("Reihenfolge", a number); the Felder
tab, each group of the document view and every choice of fields keep the API's order and never
sort by name again; the filter of the data types (`?data_type=`) only narrows them.

**Where a field's value comes from** is the choice "Wert" of its editor, three `ChoiceCard`s
side by side (stacked on a phone), each an icon, a name and one line: "Gelesen" (`ScanText`, the
model reads it; only then the description for the model), "Von Hand" (`Pencil`) and "Aus
Template" (`Braces`). "Aus Template" shows the template (`TemplateInput` with `example`: under it
what the template gives with the newest document of the field's types) and, for a saved field
whose template is unchanged, "Alle neu berechnen" (`outline`, `RefreshCw`) with the documents of
its types beside it: a `ConfirmDialog` (not `destructive`), then a toast with "Jobs ansehen".
Saving a field with values switched to a template, or with a new one, first asks: how many
documents have a value, then the figures of `POST /fields/{id}/switch-preview` in the
`ConfirmDialog` (`children`: a row per figure, the number `font-semibold tabular-nums` at the
start) and on how many of them it counted, where not on all. Leaving "Aus Template" says in an
`Alert` `note` that the values stay. Deleting a template field names how many values go. All three
count every document with a value (`GET /fields/{id}/documents/count`), also for who reads only
some of them, and name how many of them lie in the trash, where no list shows them. Without the
number nothing is switched, and the other two say that it is not known, never a smaller one.

**A field's values** stand in a third tab of its editor, "Werte" with the number of verdicts,
where the field has any in the last 90 days (`FieldValuesTab`, `GET /fields/{id}/values`): what
people did with the values read, as four numbers (`text-lg`, each with the swatch of its kind)
and the `VerdictBar` of the page "System"; then "Zuletzt gelesen", a row per value on documents
the user sees: what was read and, corrected or added, "→" what was kept (`text-sm font-semibold
tabular-nums`, a dash for nothing read), the verdict with its swatch at the end, the model's
quote below (`font-mono text-xs`, muted, one line), and the document's `BeamTitle` with its
date. A template field has the tab from the start, with what Lekto computed instead
(`ComputedValuesTab`, `GET /fields/{id}/computed`): three numbers (with a value, empty, when last
computed), then "Zuletzt berechnet", a row per document the user sees: its `BeamTitle` and the
value (an empty one a `Badge` `yellow` "leer"), below when and why (`computed.ts`: "Dokumentdatum
geändert", "beim Eingang"; for an empty one what its template misses). No verdicts.

### Presets

Things from a preset (lekto-presets, or YAML pasted) come in through one dialog,
`presets/PresetImportDialog`: an `EditorShell` `xl` of two steps that saves nothing before
"Übernehmen".

- **Entries:** where things are made. On the page "Stammdaten" who works on it finds "Importieren"
  (`outline`, `Import`; an `IconButton` on the phone) before the add button, for every kind. The
  "+" of the lenses, "Neuer Webhook ▾" and "Neue Regel ▾" (`PresetNewMenu`) open a menu: "Leer
  anlegen", "Aus lekto-presets …", "YAML einfügen …". There the dialog takes only that kind.
- **Title:** it names its object: "Presets importieren" on the page "Stammdaten", "Regeln
  importieren", "Webhooks importieren", "Lenses importieren" where it takes one kind.
- **Choose:** tabs "Aus lekto-presets" (`PresetCatalog`) and "YAML einfügen" (`PresetPaste`: a
  mono `Textarea`, a file dropped or chosen). The catalog has a search, the language and the
  kinds as `Segmented` with counts; on the phone the search takes its row and the other two share
  the next. The presets are rows of one card (as in "Lists"), the whole row a `Choice`, a chosen
  one `bg-panel` ("Choosing many"): its name, its kind (`note`), "schon da" (`muted`) where one of
  its name is here, its description, then one `text-meta` line "Bringt mit: Typgruppe
  „Finanzen“ und 3 Felder · Zuzuordnen: Kontakt „Finanzamt“" (one of a kind by name, more by
  count). `footNote` says what is chosen; on the phone, which has no footer, it ends the body.
- **Preview:** the description says nothing is saved yet. What Lekto does not read comes first
  (an `Alert`), then "Zuerst zuordnen" (`PresetReferenceRow`s): each thing the preset names but
  does not hold, "offen" (`yellow`) until it has a target, "zugeordnet" (`note`) once assigned; its
  `Segmented` ("Vorhanden", "Anlegen", "Zuordnen") or its picker at the row's end. A placeholder
  (contact, space, user, mailbox, folder) is only ever assigned. Then a card per kind, in the
  order types, groups, fields, tags, webhooks, rules, lenses, of `PresetThingRow`s that open like
  the groups of "Grouped by contact": the whole row is the button (a `ChevronRight` that turns),
  the name, one badge and one `text-xs` line of what the import does ("Wird angelegt",
  "Vorhanden, gleich", "Vorhanden · übernimmt 2 von 3 Einstellungen", then "für „Rechnung“" and
  what of it is not taken). Badges: `yellow` only where something is to do or is overwritten
  ("Ziel fehlt" while "Zuordnen" is chosen without one, "wartet auf Zuordnung", "Ziel-URL fehlt",
  "nicht übernommen", "wird überschrieben"); `note` for "anders" and "zugeordnet"; `muted` for
  "neu", "gleich", "weggelassen". A row starts open only where it needs a hand (a webhook without
  its URL). Open, it shows its target ("Vorhanden" or "Anlegen", "Zuordnen" with a
  `PresetTargetPicker`, "Weglassen"); one that differs keeps what is here ("Behalten") unless
  "Überschreiben" is chosen, the differences in a table, "Hier" beside "Aus der Datei", each value
  in the words of the thing's editor (`lib/preset-settings.ts`: a period as "10 Jahre nach
  „Dokumentdatum“", a rule's steps as its page says them), each overwritten setting a `Choice`
  whose tick takes it.
  A type, tag or field to make has "Bearbeiten" (`outline`, `Pencil`): its full editor
  (`MasterDataDialog`, `FieldDialog` with `draft`) filled in from the preset, its name fixed,
  "In die Vorschau" instead of "Speichern"; what the pickers offer holds what the import makes.
  One Lekto could not save as the preset has it ("nicht übernommen") has it too, to mend it; one
  that waits for an assignment or that the person may not create has none.
  A webhook to make asks for its "Ziel-URL" and its header values. A rule has its `Switch` at the
  row's end, held while the rule waits for what it names. A preset that holds a thing another
  holds too takes it once, without a note, unless the two differ. The counts stand only in the
  footer ("Übernimmt: 2 neu, 1 überschrieben"), "Zurück" at its start; on the phone at the end of
  the body. Every choice asks the server for the preview again, and "Übernehmen" waits until the
  preview knows it: where that failed, a `LoadProblem` stands above the preview, and the footer
  says "Die Vorschau ist nicht aktuell." It waits too while a target is missing; the footer says of
  what ("Ziel fehlt: Kontakt „Finanzamt“"). A webhook's secret is shown once after (`SecretDialog`).
- **Export:** an `IconButton` without a label (`FileOutput`, its tooltip "Exportieren",
  `PresetExportButton`) in an editor's head left of the X (`EditorShell` `headAction`), on the
  phone beside its tabs; on the page of a rule or a webhook among the head's actions. Never beside
  "Löschen". `PresetExportDialog` (`FormDialog` `lg`) shows the YAML of what is saved as a
  scroll region, what comes along and the placeholders: "Herunterladen", or "Kopieren" as its
  `alternative`. A type's fields come along by a checkbox, ticked.

### No plain data in addresses

What a person types or what comes from a document (the words of a search, an IBAN, an invoice
number) never stands in a URL: not in the address bar, not in a request to the API.

- In a URL: ids, choices (a tab, a sort, a lane), and references. A fact's value is its
  reference (`ref`, from `POST /identifiers/refs` or an answer that names the value):
  `fact=iban:<ref>:`. Its label asks the API for the value (`fact-refs.svelte.ts`). The
  conditions of the filters are sealed into one reference for their user
  (`POST /documents/conditions`): `conditions=<ref>`; the chips ask the API for what it names
  (`filter-conditions.svelte.ts`), and a lens gives its conditions with their reference.
- State that carries such data lives in the history entry: `gotoWithState(url, state)`
  (`lib/held-state.ts`), read with `entryState()` (`lib/entry-state.ts`), never from `page.state`
  itself. The back button and F5 bring it back; a plain link opens without it.
- Words go to the API in a body (`POST /documents/search`); never put them into a query.
- Not in `localStorage` either.
- **What the browser keeps belongs to its user.** A history entry names its user (`by`), and
  what it holds (the words of a search, the Beam, the name of a way back) counts for that user
  only; the remembered filters of the documents are kept with their user, apply for that user
  only and are removed on signing out. When another user signs in than the tab knew before, in
  this tab or in another one, the app starts afresh: a full load in place of the page shown, so
  that the back button does not bring it back, and nothing it held in memory stays. Signing out,
  and a session that ends, also empty what the page learned about the
  references (the conditions of the filters, the values of the facts): the next person in the
  tab does not see them. Signing out empties them twice, before the session ends and again
  after: the page still open asks for them anew in between, and what it was told then goes too. Preferences without content (sort, layout, a table's size) stay per browser.

### Selection by link

A link `/ui/documents?ids=…` shows exactly the documents it names: an assistant's selection
(`.knowledge/decisions/2026-11-01-mcp.md`, decision 9). It names them by short ids (the last 8
characters of an id) or whole ones, comma-separated, at most 100 (`lib/selection.ts`).

- The chip "Auswahl · N" (`selected`, icon `list-checks`) stands first among the active filters;
  its ✕ ends the selection.
- Filters narrow it further. Words search every document and end it.
- The remembered filters neither apply nor change while it stands.
- A document opened from the list pages through the selection as through any list, and an action
  on many takes the selection.
- Ids are no plain data ("No plain data in addresses").

Guards: `src/lib/selection.test.ts`, the selection in `routes/(app)/documents/documents.test.ts`.

### Steady layout

What a person did not touch stays where it is: choosing something, or going to another page,
moves nothing beside it.

- **A label that turns bolder when chosen** (a link of the menu, a tab, a switch, a chip that
  toggles, a lens chip) keeps its width: `SteadyText` holds the room of its bolder weight (for
  markup, the `steadyText` attachment). Never change a label's weight without it where something
  stands beside it, and add nothing when chosen (a check): an edge stays 1 px in both states.
- **The head of a page** is as high as a button, with actions beside the title or without
  (`PageHeader`, and the documents' own head).
- **The room of a scroll bar** stays reserved (`scrollbar-gutter: stable` on `html`).
- A strip of tabs that scrolls on a phone brings the chosen tab into view; that is no move.

### Sticky heads

What stays while a page scrolls stands below the header (`AppShell`, 64 px, `z-40`), never over
it, at one of its offsets: `top-16` right below it, `top-18` on the line of a desktop's tools,
`top-20` with room (the filters beside the documents, the selection bar), or where the page says
for the title of a group (`top-(--group-top)`). Nothing takes room for sticking: what stands on
a line it does not own sits in a wrapper of no height.

The documents list keeps its tools and the group at hand:

- **Desktop** (from `lg`): at the top the head is that of every page, the tools (sort,
  "Auswählen", the layout, "Lens bearbeiten") at the end of the title's line. Once the page
  moves, the title, its count and the page's search field (where the header shows only a
  magnifier, `header-search.ts`) scroll away; the tools stay on the line below the header
  (`top-18`, `z-30`), and once the head of the page has gone below the header a band behind it
  across the list (`bg-background`, a line below, `z-20`).
  The title of the group at the top (`GroupTitle`: a month, a contact, a deadline; also the groups
  of the inbox, see [Inbox](#inbox)) stands on that
  line, the tools over the end of its line, until the next group's title pushes it away. The
  filters beside the list stay as they are (`top-20`). Below `xl` the sort and "Lens bearbeiten"
  are icons (their names as tooltips).
  While the selection bar stands, it owns the line: the tools scroll away with the title, and the
  titles stick below the bar. In the document the tools follow the title and the search;
  their holder of no height is placed before the head by
  `order`, where it sticks.
- **Below the desktop**: the row of search, filters, sort, "Auswählen" and layout (below 360 px
  the search on a line of its own above the rest) sticks below
  the header (`top-16`, across the page, `bg-background`, a line below once it stands there).
  Scrolling down it steps aside behind the header, scrolling up it comes back
  (`sticky-head.ts`): only once it stands at the top, not for a few pixels, never while one types
  in it. The titles of the groups stick below it, or below the header while it is aside. On a
  tablet the selection bar owns the line as on a desktop; on a phone it stands at the bottom.
- **Scrolling away** go the filter chips, the lens's changes and notes: the filters show in the
  panel beside the list, below the desktop as the count on the filter button.
- **The header's magnifier** (where the header has no field) shows the page's own field on the
  documents page instead of opening it anew (`page-search.ts`): below the desktop its row comes
  back, on a desktop the page goes up to it, and the field takes the focus. From another page it
  opens the documents with the field focused.

### Motion

Only `motion-safe`: the sliding pill of `Segmented`, the underline of `TabBar`, the row of the
documents' tools stepping aside ("Sticky heads"), opening sheets and dialogs. Nothing moves on first show. Nothing grows over its neighbours on hover.
A spinner, a pulse of what runs and a turning chevron are `motion-safe:` too (or stop with
`motion-reduce:transition-none`), and so is the growing or sliding of what opens (a dialog, a
sheet, a menu, a popover): with reduced motion it only fades. `transition` and `transition-all` take
the place and the size with them: name what changes (`transition-colors`), or stop it for reduced
motion. `tests/design-system.test.ts` refuses one without. A scroll that code starts (to a place on a page, to a step's details, to the top)
glides only for who did not ask for less motion: its behavior comes from `lib/motion.ts`.

### Focus

The focus never falls to the page. A keyboard starts anew at the top from there, the keys of a list
or a dialog reach nothing, and a screen reader stands nowhere.

- **A control disabled while it has the focus is held.** It keeps the focus, says `aria-disabled`,
  looks disabled and takes no click and no key, until the focus leaves it; only then it is
  `disabled`. `Button` and `Chip` (with their `busy` for the time their action runs, for a chip also
  its ✕), `Switch`, `Select`, `SearchSelect`, `Segmented` and the trigger of a menu do so from
  `disabled`. A `<button>` or `<select>` of one's own says `{@attach disabledWhen(off)}`
  (`lib/disabled-when.ts`) in the place of `disabled={off}`, and nothing beside it names `disabled`:
  the attributes of a library go through `withoutDisabled`.
- **What leaves the page hands the focus on** (`lib/focus-keeper.ts`, for the whole app): to what
  comes in its place, else to the same control of the next row or chip, else of the one before, else
  to what follows in a named group (`role="group"`: the button that adds another), else to the
  control or heading right before it, never into a field one types in. A key still held presses
  nothing there, nor where a layer that opened or closed under it put the focus.
- **A layer gives it back** (a dialog, a sheet, a menu, the box of an info button) to what opened it,
  also to a button its step disabled, which is held then; or to what stands in that one's place by
  then.
- **A place that knows better gives it itself**, after the change: the field that adds a row
  (`focusAfterDelete`, [Destructive actions](#destructive-actions)), the title of a card that shows
  its next step (`focusHeading`), the row that was moved (`lib/rules/row-focus.ts`), the first entry
  that was loaded, the first field of a step of the sign-in.
- **A tab, a page of a list and what is chosen within a page keep it**, though the address changes:
  the links of `TabBar` and a `goto` of the same page say `reset: false`. Only turning a page
  scrolls to the top; `Pagination` takes the focus back to the button pressed, at either end to the
  number of the page.
- A person who went on elsewhere meanwhile is not called back.

### Keyboard shortcuts

Every shortcut stands once in `lib/shortcuts.ts`, by area (everywhere, lists, the document, the
page view, dialogs), and the dialog "Tastenkürzel" lists them. A handler asks for the shortcut
itself (`isShortcut(event, SHORTCUTS.help)`), which knows each of its keys (`wayOf`), never for a
key of its own; the sequences start with `G`.

- **Which keys:** what changes data takes ⌘ (Ctrl elsewhere) with Enter, or opens a dialog that
  asks first (R, P, #); M marks a new document seen, which "Als neu markieren" undoes. Going to an area
  is G, then its English initial (H overview, I inbox, D documents, S spaces, R rules, W webhooks;
  M master data for who reaches it, U users for admins); the second key counts for 1.5 s, Esc lets go of G, and
  any key after G is taken. One key has one meaning wherever it acts (`shortcuts.test.ts`).
- **Where they act:** `isShortcut` for a key of one character, `isNamedShortcut` for Esc, Enter and
  ⌘↵ (`lib/key-shortcut.ts`): not while one types (⌘↵ yes), also in a shadow root (the template
  editor), not under a layer the target does not stand in, not where a handler before took the key,
  and once while a key is held (J and K again and again, `repeats`). A character typed with AltGr,
  or with ⌥ alone on an Apple device, counts as one typed without (`#` on a French keyboard, Ctrl
  and Alt on Windows; ⌥3 on a British Mac). The everywhere keys listen in the capture phase
  (`GlobalShortcuts`), before the pages'. U opens "Hochladen" in the inbox at once; from another
  page it goes there with the wish in the inbox's history entry (`upload`), which the inbox opens
  and takes out, so that Back and Forward open nothing. "Verwerfen" of unsaved changes passes the
  wish on (`lib/held-state.ts`); "Abbrechen" leaves nothing open for later, nor does a wish that
  reached the inbox: a later link there carries none. ⌘↵ presses the form's
  own submit button (`pressOnKey`): never while it is disabled or busy, nor from a field of another
  form (the header's search); the template editor leaves it to the form (Enter starts a new line
  there). Esc on a document goes the way of its back link, where no field has the focus and nothing
  lies over the page.
- **The switch:** the shortcuts of a single key act only while the user has them on (Settings ›
  Profil, per user on the server, on by default; WCAG 2.1.4). It does not turn off Esc, Enter and
  ⌘↵, nor the keys of the page view, which act only while it has the focus.
- **The dialog "Tastenkürzel"** (`ShortcutsDialog`, `xl`): `?`, the account's menu ("Tastenkürzel"
  after "Einstellungen") and the settings open it. In the phone's layout (`phone`, by width) neither
  the menu of its sheet nor the settings show the entry or the card with the switch; a tablet keeps
  them. The page's areas first, marked "Diese Seite", with only the keys that act on the page (a
  shortcut's `page`: X and F in the documents, 1 to 6 and M in the inbox); the keys of an area
  only for who reaches it; with the switch off those of one key stand muted. Its list takes the focus as it opens, so
  that the keys scroll it. Its footer says whether they are on, with the way to the switch, and
  "Fertig".
- **Hints in place**, only where the shortcut acts now and never on a device one touches
  (`hinted`): in a search field at its end; in a menu item at its right (`ShortcutKeys`); on a
  button with text, an icon button or a tab in its tooltip beside its name (`ShortcutTip`,
  `IconButton`'s and `TabBar`'s `shortcut`), the button or tab as it is. A shortcut never breaks
  over two lines; the hint is for the eye, the element says it by `aria-keyshortcuts`.
- **Keys of their own:** a widget whose keys belong to it, not to the page, compares them itself:
  Enter and Esc of a field (`ChipInput`, `IdentifiersEditor`, `PeriodInput`), the arrows, Enter and
  Esc of the filters' search (`FilterSearch`), the arrows of a grid (`lib/grid-keys.ts`: the icon
  picker, `PageEditor`), B and Enter on a page of the PDF editor, which its footer names, ← and →
  through the Beam's documents (`Beam`), `=` for `+` in the page view (`PageViewer`), Esc after G
  (`lib/global-keys.ts`), Tab (`lib/tips.svelte.ts`). `design-system.test.ts` lists them, each with
  its reason, and refuses a key compared anywhere else.
- **Lists:** an item carries `data-list-item` with the document's id; J and K move the focus
  between items (`lib/list-keys.ts`), Shift+Enter opens the focused one as a page, X chooses it,
  M marks it seen; 1 to 6 go to the inbox's tabs, 1 to 3 to a document's. Back from a document
  the focus stands on it ("Back at the place").

## App

Lekto installs as an app: "Zum Home-Bildschirm" in Safari on the iPhone and
iPad, "Zum Dock hinzufügen" in Safari on the Mac, "Installieren" in Chrome and Edge. It needs
HTTPS (`localhost` aside); without it the browser offers no install and registers no service
worker, and Lekto works as a website.

- **Manifest** (`static/manifest.webmanifest`): "Lekto", starts at `/ui/`, scope `/`,
  `standalone`. Icons, rendered from
  `favicon.svg`: the owl's head alone at 192 and 512 px, a maskable one on the panel tone with
  the owl inside the safe circle, and the favicon itself. What the app is and its shortcuts
  ("Posteingang", "Dokumente": a long press on its icon) stand there in English with the German
  beside it (`…_localized`, which Chrome and Edge read from 148 on).
- **The colour of the bars** (`theme-color`) is the header's ground, `--card`, light or dark as
  the app shows itself: `static/theme.js` before the first paint, `lib/theme-color.ts` after.
- **What the device keeps:** the service worker (`src/service-worker/`) keeps, of one version
  of the app, what the device has loaded and nothing else: the start page with the files it
  preloads and `static/` when it installs, the files of a page once that page was opened. It
  does not fetch every page ahead. Every request to the API goes to the network; documents,
  pages, PDFs, thumbnails and lists never lie on the device (`lib/app-cache.ts`). A page comes
  from the network; without one the kept page starts the app.
- **Sharing to Lekto (Android):** the installed app stands in the share sheet (`share_target`:
  PDF, images, mails, what "Hochladen" takes).
  - **On the device** (`lib/shared-files.ts`) the worker keeps the files of a share under a random
    id, for an hour at most and for one person, who is signed in when the app first sees them.
    What is past its hour or someone else's goes at the start, when the app comes to the front and
    when the next share comes; signing out removes all of it. At most 50 files and 500 MB of all
    shares lie there: a new share takes what fits and pushes out the oldest. A file too large for
    what is left is skipped and a smaller one after it still taken. An uploaded file leaves the
    device when its upload has a result (uploaded, a duplicate, skipped); one that failed stays,
    and its row in the inbox's summary leads back to the share with "Erneut versuchen" once the
    whole share is through.
  - **The page `/share`** uploads nothing by itself. It shows each share that waits in a card of
    its own: first the one that just came (its id stands in the address until it is decided), then
    the others, the newest first, titled "Um 14:05 geteilt, noch nicht hochgeladen". A card lists
    the files (name, size) and asks, "Verwerfen" (`ghost`) then "Hochladen" (`default`): any
    website can share files with the app, so those of one share never go up with another's.
    "Hochladen" hands them to the upload (into the personal space, as "Hochladen" does) and goes
    on to the inbox, which shows what came of them; "Verwerfen" removes them at once, and goes
    there after the last card. Both buttons count only once the page has stood in front as it is
    for a second (`aria-disabled` and dimmed until then, again whenever the window comes to the
    front and when a card went).
  - **What did not come through** is never left out in silence. The worker names in the address
    how many files the limits left out (`left=n`, a count that names no file), and the card says so
    in an `Alert` `warning`, with the limits and that they can be shared again once these are
    uploaded ("3 geteilte Dateien wurden ausgelassen: …"). Where none fitted, the device could
    keep none (`unkept`), had no worker to take them (`missed`: the share came to Lekto itself,
    which reads none of it) or the share is gone by now, the page says that: in an `Alert`
    `warning` above the shares that wait, else in its empty note.
  - **What still waits** (nobody answered, or a new share or a closed app broke its upload off) the
    inbox says below the summary of the uploads: `SharedWaiting`, an `Alert` `warning` with
    "Zeigen", which leads to `/share`. What the summary names is not said twice.
- **Installing from the upload:** in the dialog "Hochladen", under the drop area and set off by a
  line, one hint (`text-sm`, muted, with its icon): on Android in the browser, while the browser
  offers the install, "Schneller aus dem Teilen-Menü: App installieren" (a link button that opens
  the browser's own question). The installed app shows none.
- **The shortcut (iPhone, iPad, Mac):** the shortcut "An Lekto
  senden" (added through its iCloud link) sends shared files with a token that may only
  upload. The server names the link (`LEKTO_UI_SHORTCUT_URL`, in `GET /auth/me`); without one the
  web UI shows nothing of the shortcut, neither card nor hint. Its card stands first in Settings › API-Tokens, on Apple devices
  only, built like the tokens' card: title and a line of what it does; its action, "Einrichten",
  stands under them.
  Setting it up creates the token "Kurzbefehl · iPhone" (iPad, Mac) and shows, in a dialog, the
  token and Lekto's address in the order the Shortcuts app asks for them, each with a copy
  button, then "Zu Kurzbefehle hinzufügen" (the link) and "Ist gesichert". Once a token that only
  uploads exists, the card says "Eingerichtet" (`green` badge), shows the three ways (share menu
  on iPhone and iPad, share menu on the Mac, Finder's quick actions) and offers "Weiteres Gerät
  einrichten". The dialog "Hochladen" on an Apple device without such a token carries the hint
  "Schneller aus dem Teilen-Menü: Kurzbefehl einrichten", leading to that card; Android's hint
  stands in its place there.
- **Notifications** (Settings › Benachrichtigungen), four cards:
  - _Dieses Gerät_: "Benachrichtigungen einschalten" (the browser asks for leave on that tap);
    once on, the `green` badge "An", "Test senden" and "Ausschalten". On an iPhone or iPad in
    Safari a `tip` alert instead, the three steps into the app on the Home Screen; a browser
    without push, or a server without a key, says so in one line. Blocked notifications get a
    `warning` alert with the steps for this browser: the app in the Dock has settings of its own,
    apart from Safari's; Chrome and Edge through the symbol in the address bar; macOS's own
    leave; then reload.
  - _Wann_: a switch per kind, taking effect at once: documents wait, a webhook was switched off,
    for who keeps the intake a mailbox or a folder fails, for who manages the system a job gave
    up.
  - _Sperrbildschirm_: "Titel der Dokumente zeigen" (on), else only how many.
  - _Geräte_: name, "dieses Gerät", when last delivered, removed through a trash button and a
    confirmation.
- **A notification** is worded by the service worker in the device's language
  (`lib/push-text.ts`): "3 Dokumente warten auf Dich" with up to three titles, or the name of the
  mailbox or webhook. A tap opens the document if it is one, else the inbox or the page of what
  it names, in an open window of the app if there is one: the worker asks the app, which goes
  there through its router (`lib/app-open.ts`), so nothing loads anew, uploads go on and unsaved
  changes ask as on every way out; only a window that does not answer is loaded at the address.
  The app's icon carries the count
  of the person's own inbox, set by a notification and kept by the open app, also for an admin
  whose counter counts everyone's. Only the open app can lower it; no push says that nothing
  waits any more. The app that finds nothing waiting closes the
  notification that still says so. A notification that replaces one of its kind (the same tag:
  "4 Dokumente warten" after "3 Dokumente warten") comes silently, without sound or vibration;
  only the first of a while rings.
- **Signing out gives the device up:** before the session ends, the app removes this browser's
  device at the server, ends its subscription, closes the notifications it still shows and
  clears the icon's number (`leaveDevice`); whoever signs in again switches notifications on
  again. A session that only
  runs out keeps the device. A subscription that is none of the signed-in user's devices (someone
  else's, who never signed out, or one removed elsewhere) ends when the app starts
  (`settleSubscription`).
- **A browser may give the device another address:** the device notes for whom notifications were
  switched on and under which address (`lib/push-subscription.ts`). The service worker, told by
  the browser (`pushsubscriptionchange`), or else the next start of the app enters the new
  address in place of the old one; the person keeps their notifications and hears nothing of it.
- **A new version:** a toast that stays until it is answered, "Neue Version bereit" with the
  action "Neu laden"; its ✕ puts it off until the app starts again. It is the one toast that
  waits for the person ("Alerts"). "Neu laden" asks before it loses what is not saved ("Saving and
  leaving"), before the new worker takes over; "Abbrechen" keeps the toast. A page that already
  runs the new version (it was reloaded) takes the new worker without a word.
- **Safe areas:** the page reaches under the notch and the home indicator (`viewport-fit=cover`;
  the status bar stays opaque, `apple-mobile-web-app-status-bar-style` `default`). The shell
  keeps the side insets free; full-screen editors on the phone, bars stuck to the bottom, sheets
  from below and the menu sheet, fixed buttons and toasts keep theirs
  (`env(safe-area-inset-*)`, at least the padding they had), also at the sides of a phone held
  sideways: `FULL_SCREEN` pads those of an editor, `ui/sheet` pads the sides a sheet touches and sets
  its X off the edge, so a sheet adds padding of its own at such a side only by the side
  (`data-[side=right]:pr-…`).
- **Offline:** while the device has no connection, the header shows the badge "Offline" beside
  the logo (`Badge`, `muted`, `md`, `wifi-off`). `LoadProblem` says "Keine Verbindung …" in place
  of its problem and tries again by itself once the device is back online. A start without a
  connection ends on the error page with "Keine Verbindung", which loads again by itself; so
  does the way to a page this device never opened, whose files it does not have.
  Nothing is written offline: an action fails as it does without the server ("Der Server ist
  nicht erreichbar.").
- **The server behind a proxy:** while Lekto restarts, a proxy in front answers 502, 503 or 504,
  or a plain 500 (Traefik, while its service is empty): any 5xx without Lekto's problem details.
  That is the same as no answer: a page of the app comes from the device then, never the
  proxy's error page, and a call says "Der Server ist nicht erreichbar." The person stays
  signed in; only the API's 401 ends a session.
  What could not load then asks again by itself, with the waits of the event stream (5 s,
  doubled up to a minute; one count and one moment for the tab, so the cards of a page ask
  together): `LoadProblem` its retry, the error page of a start by loading again, each with
  "Lekto versucht es von selbst erneut." below the problem. It does not say "restarting". Any
  other problem waits for the person.
- **Parts loaded on demand** (`OnDemand`, `loadPart`: the Beam, the dialogs of the master data,
  the import of presets, the editor of a lens, the conditions of the filter bar, "PDF bearbeiten",
  the template editor, the PDF viewer): no page loads one with its first picture
  (`design-system.test.ts`). Until a part is there "Lädt …" stands in its place. A file that does
  not arrive never takes the page with it. Its problem stands in the part's place
  (`LoadProblem`); what opens over the page closes again and says so in a toast, and the next
  click loads it anew. Where an update took the file away no retry helps: "Lekto wurde
  aktualisiert. Lade die Seite neu." with "Neu laden", which asks before it loses what is not
  saved. The same where a page comes in place of an answer (a proxy that asks to sign in again):
  "Die Antwort kam nicht von Lekto. Lade die Seite neu."

## Touch targets

- **Phone (below `sm`):** every control is at least 44 × 44 px. A smaller visual element gets an
  invisible larger hit area: `max-sm:hit-area` (`app.css`), 44 px around its middle. No inset is
  counted by hand there (`max-sm:after:-inset-*`; `design-system.test.ts`): it forgets the border.
  The ✕ of a chip reaches to its free sides (`ChipRemove`). Neighbouring targets do not overlap.
- **Desktop:** at least 32 px for controls in rows and cards, 40 px elsewhere. No target is smaller
  than 24 × 24 px.
- The components implement this (`Button`, `IconButton`, `Chip`, `Segmented`, `TabBar`, `Select`,
  `Switch`, `ChoiceBox`, `InfoTip`, `BackLink`, `InboxMark`, the rows of `ui/dropdown-menu` and
  `ui/command`, the ✕ of `ui/dialog`, `ui/sheet` and a toast, a toast's buttons). Every small
  size of `Button` (`sm`, `sm-phone-icon`, `icon-sm`) brings its hit area. Pages do not add sizes
  by hand.
- **Exceptions**, each marked `data-small-target` in the markup, which the
  layout spec skips and `design-system.test.ts` allows only here:
  - The segments of the processing band (`ProcessingBand`): 32 px tall on a phone, the stripes
    beside them 3 px, and as narrow as their share of the run.
  - The months of a year in the period filter (`PeriodFacet`): twelve bars in one row, 26 px wide
    on a phone and 20 px wider, 48 px tall.
  - The years of the period filter on a desktop (`PeriodFacet`): a bar each (and "Früher" and
    "Später"), 44 px tall, the whole archive in one row, as narrow as its years leave them. A phone
    has no bar to tap: two handles of 44 px under the bars choose the years.

## Accessibility baseline

What the components already guarantee and new code keeps:

- every control has a name; icon-only buttons through `IconButton`'s label, which includes the
  object's name in lists ("Test an „Home Assistant“ senden");
- every input has a label; errors are tied to their field;
- headings in order; one `<h1>` per page;
- a visible focus everywhere (`:focus-visible` in `app.css`); a skip link to the content;
- state by icon and word, not colour alone;
- `aria-current` in navigation and tabs, `aria-pressed` on toggles;
- `aria-keyshortcuts` on every element a shortcut presses, while the shortcut acts.

## Texts

Every text a user reads is in `messages/en.json` and `messages/de.json` (`no-raw-text.test.ts`).

A setting is named by its name with dots, as the configuration file nests it and
`GET /configuration` gives it (`key`): "Lekto holt keine Logos:
master_data.contact.logo_fetch_enabled ist aus.", `public_url`, `pdf.separator_codes`. Never its
variable (`LEKTO_…`): that is for those who run Lekto, in `docs/`.

### German

- **Form of address: the polite "Du" with a capital D**: Du, Dich, Dir, Dein, Deine, Euch, Euer.
  Never "Sie", never a lowercase "du".
- Short sentences, active voice, no jargon a user does not know. Technical reasons from the API
  are translated, and what they name with them: a right, a size, a file type, a period stand in the
  words of the UI, never as the API sends them (`x-reasons` gives the kind of each).
- Buttons are verbs or verb phrases ("Als gesehen markieren", not "Gesehen").
  A button that opens the menu or the dialog of a thing bears the thing's name: "Tags", "Kontakt",
  "Typ", "Mehr", "Details", "Wartung", "Release Notes", "Prompt".
  The one form of a noun: the action that creates in the head of a page or list is "Neue/r/s X"
  ("Neue Regel", "Neuer Webhook", "Neues Postfach"); elsewhere "Anlegen".

### Words

| Concept                                         | German              | English              |
| ----------------------------------------------- | ------------------- | -------------------- |
| Save a form                                     | Speichern           | Save                 |
| Leave without saving                            | Abbrechen           | Cancel               |
| Discard unsaved changes                         | Verwerfen           | Discard              |
| Enabled / disabled (rules, webhooks, mailboxes) | Aktiv / Pausiert    | Active / Paused      |
| Enabled / disabled (users)                      | Aktiv / Deaktiviert | Active / Deactivated |
| Create                                          | Anlegen             | Create               |
| Delete                                          | Löschen             | Delete               |

One thing has one name (`messages-tone.test.ts` keeps the other words out):

| Thing                                      | German                      | English                     | Not                                                    |
| ------------------------------------------ | --------------------------- | --------------------------- | ------------------------------------------------------ |
| A rule, webhook, mailbox or folder at work | aktiv, aktivieren           | active, activate            | eingeschaltet, switched on                             |
| One of them at rest                        | pausiert, pausieren         | paused, pause               | ausgeschaltet, abgeschaltet, switched off              |
| A rule for mails or for files              | Mail-Regel, Ordner-Regel    | mail rule, folder rule      | Mailregel, Ordnerregel                                 |
| What a rule would change                   | Probelauf                   | dry run                     | Vorschau, preview                                      |
| Who a webhook belongs to                   | Inhaber                     | owner                       | Besitzer                                               |
| The model that reads the page images       | VLM                         | VLM                         | Bildmodell, Vision-Sprachmodell, vision language model |
| What a rule or a webhook fills in          | Template                    | template                    | Vorlage                                                |
| An API token                               | das Token                   | token                       | der Token                                              |
| The second step of a sign-in               | zweiter Faktor              | second factor               | Zwei-Faktor-Anmeldung, two-factor                      |
| The name one signs in with                 | Benutzername                | username                    | Benutzer, user name                                    |
| Several persons                            | Personen                    | people                      | persons                                                |
| The channels a document comes in by        | Web, API, Migration, E-Mail | Web, API, migration, e-mail | Web-Oberfläche, Mail                                   |
| What Lekto does with a document            | Verarbeitung                | processing                  | Pipeline                                               |
| What a person decides                      | Entscheidung                | decision                    | Entscheid                                              |
| How documents belong together              | Bezug                       | relation                    | Beziehung                                              |
| To give a contact a value as identifier    | anheften                    | attach                      | pin                                                    |

A text that names a label of the UI in quotes („Genau prüfen“) writes it as the label reads, in its
language; the same guard looks each one up. Quotes that are none, an example or what a phone's
settings say, stand in its list.

### Glossary

Product terms stay as they are in both languages: **Lens** (plural Lenses), **Space**, **Stream**.
Other terms are translated: Posteingang (Inbox), Dokumente (Documents), Erwartet (Expected),
Regeln (Rules), Stammdaten (Master data), Nutzer (Users), Kontakt, Dokumenttyp, Tag, Thema
(Topic), Gruppe (Group), Feld (Field), Fakt (Fact), Kennung (Identifier), Bezug (Relation), Lane
names Erledigt, Prüfen, Eingreifen, In Verarbeitung.

**Fassung** (Version): one original of a document. A document has versions 1,
2, …; a new one comes in when a person replaces the file or edits the pages, none is
overwritten. The files tab lists them (`DocumentVersions`), the current one with `Badge`
`primary` "Aktuell", each with "Herunterladen" (`ghost`, `sm`). An editor puts a new file in the
place of the current one with "Neue Fassung hochladen" (`secondary`, `sm`, in the card's head;
not for a mail nor while the document is processed: `canReplaceFile`),
asked with a `ConfirmDialog` that is not destructive (the current file stays); processing runs
again, keeps what a person confirmed, and the document waits in the inbox ("Die Datei hat sich
geändert: prüfe, was Lekto darin liest."). Where the new version reads something else than was
confirmed, the field keeps the confirmed value and its card says so ("In der
neuen Fassung steht hier etwas anderes.") with a line "Neu gelesen: …" (the label muted, as
"Antwort des Modells"); confirming keeps the value, taking the new one means setting it. The
title's note in the review has the same line, the title in quotes. The same upload (`VersionUpload`) stands in the
document's menu "…", beside "PDF bearbeiten" (see [Page stack](#page-stack)). A version split
off another document says so on a line of its own, "Abgetrennt aus" and that document's title
as it is now (`BeamTitle`);
where it is gone or the viewer may not read it, "Abgetrennt aus „…“" with the title of then. A
stack split at its separator sheets when it came in keeps the stack as
version 1 and says of version 2 "Am Trennblatt getrennt: S. 1–3 von Fassung 1"; its other parts
are documents of their own, split off it. The processing step is "Trennung", its line "2
Trennblätter (S. 4 und 8): 3 Teile", "Kein Trennblatt", or why it did not look: "Teil eines
getrennten Stapels", "Von Hand abgetrennt", "Nicht bei einer neuen Fassung", "Nicht bei der
Migration", "Nicht bei E-Mails", "Ausgeschaltet". Its details (the
step stays a card of its own, not part of "Annahme"): rows for the codes it looked for
(mono), the sheets it found with the format of their code and the other codes it read (format
and page, never their text); the stack as a row of pages
(`SeparationDetails`), the sheets hatched, each part under a bracket with "Teil 1", and below
where the parts went, "Teil 1 · S. 1–4 → Fassung 2 dieses Dokuments", the others by their title
now (`BeamTitle`) with their lane. A part of a stack says "Herkunft: Teil 2 von 2 aus" and the
stack's title, and shows the stack with its own pages marked ("dieses Dokument"); pages a person
split off say "Mit „PDF bearbeiten“ abgetrennt aus"; a document without a sheet shows its pages
with a dot where a code was read; where the step did not look, a row "Warum" says why.
A merge says "Zusammengeführt aus Fassung 1 und „…“", and a version that came along from a merged
document says where from before how it came: "Aus „…“ (dort Fassung 1) · Eingegangen".

**Fakt, Kennung, Nummer**: three words, each for one thing.

- A **Fakt** (fact) is anything Lekto reads in one document: names, identifiers, numbers, dates.
- A **Kennung** (identifier) is a value that tells who: which contact a document comes from, or
  whose it is (IBAN, customer or contract number, e-mail address, domain). It is the
  same word in the master data (a contact's, a person's own in the profile) and among a
  document's facts.
- **Nummer** (number) stands only in the name of a kind ("Kundennummer", "Rechnungsnummer"),
  never alone: the card, the filter and a rule's condition say "Fakten", "Fakt"; one that tells
  who is a "Kennung" ("Eigene Kennungen", not "Eigene Nummern").

### Formats

Dates and numbers follow the UI language (`Intl`): day, month and year with dots, `123,45 €` in
German. Durations are short and do not wrap ("4,2s", "1m 3s"). Every format comes from
`lib/i18n.ts`, one way each: `formatMoment` (medium in lines, `short` in table rows; with seconds
only in a log whose entries lie seconds apart: the start of a run, the attempts of a delivery),
`formatTime` for a time alone (with seconds in such a log), `formatPercent`, `formatList` for a list
within a sentence ("A, B und C"; never an `Intl.ListFormat` of one's own; a short list that stands
on its own, a cell, a line of values, a tooltip, takes `join(', ')`), `browserZone`, `quoted` for a
quoted name („…“, “…”). A number a message counts with (`count`, `total`, `done`, `pages`, …) is
written `formatNumber(…)` where the message is called ("12.345 Mails"), never raw or as `String(…)`;
no component reads a locale or a time zone of its own, nothing beside `lib/i18n.ts` and
`lib/dates.ts` formats with `Intl` or `toLocale…String` (`design-system.test.ts`), and no quotation
mark stands in code.

A text with a number right before what it counts has its singular beside it, `<key>_one` ("1
Dokument", never "1 Dokumente"); a text counts one thing, two of them are two texts. A reason of the
API has no singular to choose and says its number apart ("Versuche: 3"). `messages.test.ts` holds
both languages to it.

A number and its unit never break apart: the messages join them with a
no-break space (U+00A0): "12 MB", "300 dpi", "87 %", "5 Min.", "S. 3" (`messages.test.ts`).
A number typed into a field is read and shown in the UI language: the groups
go and the decimal separator is the language's (`readNumber`, `shownNumber`); "1.234,5" in
German is 1234.5. A number or an amount of a document is never rounded: it stands with every
digit, an amount with at least those of its currency (`formatDecimal`, `formatMoney`:
"0,2875 €", "12,50 €").

Identifiers stand as they are printed wherever they are shown: an IBAN in groups of four
(`DE89 3704 0044 0532 0130 00`), whether the API sends it as kept or as written; other values as
they are kept (`printed` in `lib/identifiers.ts`). An input holds the value as kept.

### Names of people

A person reads as their display name, else their username, everywhere: `userLabel` where the UI
has the user, and a `name` the API sends for a user follows the same rule (`User.label`). A
choice among users adds the username where it differs (`userChoice`: "Jane Doe (erika)"). A
deleted user keeps their name where the history names them, with "(gelöscht)" after it
(`userLabel`, `userChoice`). A choice offers the active users only; a deactivated or deleted
user stands there only as the choice made before, with "(deaktiviert)" or "(gelöscht)" after the
name (`userChoice`). A save the API refuses for a person chosen says so on the row: "deactivated"
where the master data know them so, else "deleted or no longer visible".
A text that says who sees a document ("visible to", newly visible, the dry run) and the chips
under "Sichtbar für" of the filing name active members only; the list of a space's members stays
whole.

A decision a person made through an API token (a script, an assistant over MCP) names the token
after them, as it was named then: "John über Token „Claude“", "Bestätigt von Dir über Token
„Claude“" (`viaToken`). It stands wherever the person stands: under done in the inbox and in the
log of a document; an entry outside processing (a change, a move, a rule applied) names who set
it off ("von John über Token „Claude“"). Guard: `src/lib/via-token.test.ts`.

## Exceptions

Allowed outside the token rules:

| Where                                                                                                                                                                                                                 | What                                                                                                                                                                                  |
| --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `PageViewer`, `DocumentThumb`, `CodeThumb`, `ContactAvatar`, `TotpCard`                                                                                                                                               | `bg-white` under paper, logos and the QR code                                                                                                                                         |
| Overlays of `ui/dialog`, `ui/alert-dialog`, `ui/sheet` (`ui/layer-look.ts`)                                                                                                                                           | `bg-black/*`: the dimmed page behind a dialog, as shadcn draws it                                                                                                                     |
| The sign-in page, the error page                                                                                                                                                                                      | a font size beyond the scale for the wordmark                                                                                                                                         |
| The sign-in page                                                                                                                                                                                                      | taller fields; the code to type in large digits                                                                                                                                       |
| `DocumentFiles`                                                                                                                                                                                                       | `hsl()` from data: the fingerprint colour from the file's hash                                                                                                                        |
| `ColorPicker`, `lib/colors.ts`, `lib/theme-color.ts`                                                                                                                                                                  | a colour as a value: a tag's own colour, the picker's start and the themes' grounds its contrast is computed against; the browser's bars (`tests/app.test.ts` holds them to `--card`) |
| `PageViewer`, `PageImages`, `CodeThumb`, `ProcessingBand`, `ProcessingGraph`, `StepDetails`, `DocumentFiles`, `PeriodFacet`, `FilterValues`, `StreamView`, `AutomationTab`, `VerdictBar`, `Meter`, the documents page | `style=` and `style:` with sizes and places from data (zoom, durations, bars, columns) or measured (the sticky bars of the list)                                                      |
| `ColorPicker`, `TagsPanel`, `TagPickerList`, `DocumentFiles`, the documents page                                                                                                                                      | `style=` that sets a custom property a class reads, from data (`--depth`, `--steps`, `--chip-bg` from a token)                                                                        |
| `lib/templates/codemirror.ts`                                                                                                                                                                                         | its own theme, inside the editor's shadow root                                                                                                                                        |
| `.lc-tooltip-*` in `app.css`                                                                                                                                                                                          | LayerChart override: the ground of the library's tooltip                                                                                                                              |
| `ui/*`                                                                                                                                                                                                                | shadcn internals (`data-[…]` variants); their look follows this document                                                                                                              |
| `SelectionBar`                                                                                                                                                                                                        | `Card size="flush"` with side padding only; its rows or buttons pad themselves top and bottom                                                                                         |
| The card of the API tokens (`components/TokensCard.svelte`)                                                                                                                                                           | today from the browser's clock: a token's last day ends at midnight in the browser's time                                                                                             |
| `document/DocumentProcessing.svelte`, `document/ReceiptEdit.svelte`, `system/JobsTab.svelte`, `lib/step-look.ts`, `lib/file-passport.ts`, `routes/(app)/dev/components/+page.svelte`                                  | the browser's clock for a moment, no day: how long a step runs or has left, how long ago a job ended, the latest minute a field takes, samples                                        |

A new exception needs a row here and, where a guard test would refuse it, its entry in
`tests/design-system.test.ts` (`EXCEPTIONS`). The theme of CodeMirror and the override of
LayerChart stand here without one.

## Enforcement

- **Guard tests** (Vitest) fail `pnpm test` when a rule is broken. Each case is named after the rule
  it holds, so their names are the list of what is checked:
  - `tests/design-system.test.ts`: the rules of this document that a machine can check, over every
    component, page and module, a class behind any variant (`sm:`, `hover:`) as without;
    `COMPONENTS.md` and the table of [Exceptions](#exceptions) too;
  - `tests/no-raw-text.test.ts`, `tests/no-raw-choice.test.ts`: no raw text in markup, no raw
    checkbox or radio;
  - `tests/messages-tone.test.ts`: how the German texts address the reader and name things
    ("Fakt, Kennung, Nummer");
  - `tests/app.test.ts`, `src/lib/app-cache.test.ts`: the installed app and what its service worker
    keeps ("App");
  - `tests/back.test.ts`: whatever opens over a page closes with the back button ("Saving and
    leaving");
  - `src/lib/components/help-tips.test.ts`: one box of help at a time ("Help and tooltips");
  - `src/lib/via-token.test.ts`: a person's API token is named through `viaToken` ("Names of
    people").

  A list of exceptions may only shrink: a file that no longer breaks the rule fails the test until
  it is taken out. How the tests themselves are written stands in `README.md` ("Tests").

- **Layout spec** (Playwright, `tests/e2e/layout.spec.ts`): every area at 320, 390, 1024 and 1440
  px. No horizontal overflow, no text that sticks out of its box, 44 px targets on the phone and 24
  px wider (a larger invisible hit area counts), no console error. It creates what the pages show (a
  contact, a type with a title pattern and a field, a tag, a space, a rule, a webhook, a paused
  mailbox with a mail rule, a paused intake folder with a folder rule, all with a word of 60
  characters in their names; a document, a document in the trash, a deleted user where the instance
  has none yet) and deletes it again (all but the deleted user, who stays: at most one per
  instance), visits their pages too, measures the trash also in its selection mode, and opens one of
  each frame: the navigation sheet and the filter sheet of the phone, a dialog, a form dialog, an
  editor, a question, a menu. On a phone held sideways (844 × 390) these frames, "PDF bearbeiten"
  and a calendar stand within the window, with at least 120 px for what scrolls in them, a field
  wholly in sight beside the keyboard and none in less than 16 px. A new frame gets its entry in
  `FRAMES`, a new page in `PATHS`, a page in another state in `STATES`. `tests/layout-paths.test.ts`
  fails for a page under `src/routes` or a tab the spec does not measure, but those it lists with
  why, and for a page or tab measured twice. CI runs it for every pull request that touches `web/`.
- **Living style guide:** `/dev/components` (development builds) shows every component in every
  variant and size, in light and dark. A new component or variant is added there first. A
  guard holds it: a component this document names stands on the page, or in the guard's list of
  parts of one feature that need that feature's data; the list may only shrink. Each size of
  `Button` stands on the page too, and has a caller.
- **Visual spec** (Playwright, `tests/e2e/visual.spec.ts`): each section of `/dev/components` as
  an image, light and dark, on a desktop and a phone, compared with its reference image; CI only
  (Chromium, job `e2e`). A change that shows brings its new images in the same pull request
  (`web/README.md`, "Visual spec"). A change of a building block that the spec does not see
  shows it on the style guide first.
- **Review:** every pull request that touches `web/` confirms it follows this document (the
  checklist of `.github/pull_request_template.md`); a deviation needs a change of this document
  in the same pull request.
