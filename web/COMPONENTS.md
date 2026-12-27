# Lekto components

Every component of the web UI in one line, by what it is for. Read this before building
anything in `web/`: a need this index meets is met by its component. If one comes close but not
quite, extend it (a variant, a size, a prop) and change its line; a second component for the same
need is not allowed ([DESIGN.md](DESIGN.md), "Principles"). How a component looks and when it is
used stands in [DESIGN.md](DESIGN.md), in the section its line names; `/dev/components` shows
the building blocks.

- **Building blocks** know no single area of Lekto: a field, a chip, a dialog, a document's
  title. Use them wherever their need comes up, also where one has a single user so far.
- **Parts of a feature** show or change something of one area (a document's facts, a rule's
  conditions, a tab of the page "System") and stand under it. Where that thing appears elsewhere,
  the part is used there too; one that turns general becomes a building block (its line moves,
  its name may become more general).
- Names are paths below `src/lib/components/` without `.svelte`; `ui/…` are the primitives
  (shadcn-svelte on bits-ui), one line per folder.
- A new component gets its line in the same commit, a removed one loses it. A guard holds it
  (`tests/design-system.test.ts`): every component stands here once, every name here is a
  component, and every section named is a heading of DESIGN.md.

## Building blocks

### Page frame and headings

| Component           | For                                                                         | DESIGN.md                                        |
| ------------------- | --------------------------------------------------------------------------- | ------------------------------------------------ |
| `AppShell`          | The frame of every signed-in page: header, menu, navigation sheet, width    | [Page frame](DESIGN.md#page-frame)               |
| `page/PageHeader`   | The head of every page: back link, title, subtitle, actions                 | [Page frame](DESIGN.md#page-frame)               |
| `page/PageTitle`    | The page's one `<h1>`, with hyphenation                                     | [Page frame](DESIGN.md#page-frame)               |
| `page/SectionTitle` | The title of a section (`<h2>`) or of a card or pane, level apart from size | [Typography](DESIGN.md#typography)               |
| `page/Eyebrow`      | The small uppercase label above a group                                     | [Typography](DESIGN.md#typography)               |
| `BackLink`          | The way back to the list a page came from, with its state                   | [Page frame](DESIGN.md#page-frame)               |
| `LateTitle`         | Says a page's title to a screen reader once its name is loaded              | [Page frame](DESIGN.md#page-frame)               |
| `TabBar`            | The tabs of a page, as links                                                | [Tabs and switches](DESIGN.md#tabs-and-switches) |
| `Logo`              | The owl's head before the wordmark                                          | [Logo and owl](DESIGN.md#logo-and-owl)           |
| `Mascot`            | The owl as a figure, only at its places                                     | [Logo and owl](DESIGN.md#logo-and-owl)           |
| `OnDemand`          | A part of the app whose code loads on first use, and says when it does not  | [App](DESIGN.md#app)                             |
| `HeaderSearch`      | The search field of the header, on every page                               | [Navigation](DESIGN.md#navigation)               |

### States and messages

| Component     | For                                                                 | DESIGN.md                                        |
| ------------- | ------------------------------------------------------------------- | ------------------------------------------------ |
| `Loading`     | "Loading …" where a page or panel waits, announced                  | [States](DESIGN.md#states)                       |
| `ui/skeleton` | A placeholder in the shape of what loads                            | [States](DESIGN.md#states)                       |
| `LoadProblem` | A page or panel could not load: what went wrong, a way to try again | [States](DESIGN.md#states)                       |
| `EmptyNote`   | A list or card with nothing in it: the dashed box with its words    | [States](DESIGN.md#states)                       |
| `ui/alert`    | A box of tone (note, warning, error, tip) with its icon             | [Alerts](DESIGN.md#alerts)                       |
| `ui/sonner`   | Toasts that confirm what has finished                               | [Alerts](DESIGN.md#alerts)                       |
| `AlertDot`    | A dot beside a label that something there needs a look              | [Tabs and switches](DESIGN.md#tabs-and-switches) |
| `BulkHint`    | How far an action on many has come, then what it skipped            | [Lists](DESIGN.md#lists)                         |
| `BulkSkipped` | The documents an action on many left as they were, each with why    | [Lists](DESIGN.md#lists)                         |

### Buttons and menus

| Component          | For                                                         | DESIGN.md                                          |
| ------------------ | ----------------------------------------------------------- | -------------------------------------------------- |
| `ui/button`        | Every button with text, in its variant and size             | [Buttons](DESIGN.md#buttons)                       |
| `IconButton`       | A button with an icon only, its label as tooltip and name   | [Buttons](DESIGN.md#buttons)                       |
| `EditButton`       | The pencil at the end of a row that opens the item's editor | [Lists](DESIGN.md#lists)                           |
| `ShortcutTip`      | A button with text whose shortcut stands in its tooltip     | [Keyboard shortcuts](DESIGN.md#keyboard-shortcuts) |
| `ui/dropdown-menu` | A menu of several actions of one object ("…")               | [Buttons](DESIGN.md#buttons)                       |
| `SortMenu`         | The sort of a list as a compact menu                        | [Master data tabs](DESIGN.md#master-data-tabs)     |

### Fields and forms

| Component         | For                                                                    | DESIGN.md                                                    |
| ----------------- | ---------------------------------------------------------------------- | ------------------------------------------------------------ |
| `ui/field`        | A field's frame: label, control, description, error                    | [Fields](DESIGN.md#fields)                                   |
| `ui/label`        | A label of a control                                                   | [Fields](DESIGN.md#fields)                                   |
| `ui/input`        | A line of text                                                         | [Fields](DESIGN.md#fields)                                   |
| `ui/textarea`     | Several lines of text                                                  | [Fields](DESIGN.md#fields)                                   |
| `HintLabel`       | A field's label with its help behind an info button                    | [Fields](DESIGN.md#fields)                                   |
| `SearchField`     | Every search field, as high as every field                             | [Fields](DESIGN.md#fields)                                   |
| `KeyHint`         | The key of a shortcut: in a search field, in the key list              | [Fields](DESIGN.md#fields)                                   |
| `Select`          | A choice from a short, fixed list                                      | [Fields](DESIGN.md#fields)                                   |
| `SearchSelect`    | A choice from a long list by searching (contact, type, topic)          | [Fields](DESIGN.md#fields)                                   |
| `MultiPicker`     | Several values from a list: chips and checkboxes with a filter         | [Fields](DESIGN.md#fields)                                   |
| `PickerShell`     | The frame of a choice by searching: popover, on a phone a sheet        | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors) |
| `CreateOffer`     | "„…“ anlegen …" in a picker whose search finds no tag so named         | [Fields](DESIGN.md#fields)                                   |
| `OfferIcon`       | The icon of a picker's offer: to make a name, or to propose it         | [Fields](DESIGN.md#fields)                                   |
| `TagPicker`       | The one field for tags, groups and topics                              | [Fields](DESIGN.md#fields)                                   |
| `TagPickerDialog` | Several tags of one scope, chosen in a dialog                          | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors) |
| `TagPickerList`   | The list of `TagPicker` and `TagPickerDialog`: search and every tag    | [Fields](DESIGN.md#fields)                                   |
| `DateInput`       | A date (and time) in the language of the UI; no native date field      | [Fields](DESIGN.md#fields)                                   |
| `PeriodInput`     | A period: from and to, or written as one (`2026-Q2`)                   | [Fields](DESIGN.md#fields)                                   |
| `ChipInput`       | Free values as chips in a field (a contact's other spellings)          | [Fields](DESIGN.md#fields)                                   |
| `ColorPicker`     | A colour of the palette, an own one, or none                           | [Fields](DESIGN.md#fields)                                   |
| `IconPicker`      | An icon, or none                                                       | [Fields](DESIGN.md#fields)                                   |
| `IconPickerPanel` | The open part of `IconPicker`: icons by area and a search              | [Fields](DESIGN.md#fields)                                   |
| `FieldValueInput` | The input for one field value by its data type                         | [Fields](DESIGN.md#fields)                                   |
| `AsyncForm`       | A form whose submit runs a request: busy, errors, a second submit held | [Saving and leaving](DESIGN.md#saving-and-leaving)           |
| `UnsavedGuard`    | Asks before unsaved changes are lost                                   | [Saving and leaving](DESIGN.md#saving-and-leaving)           |

### Choices, switches, steps

| Component    | For                                                                    | DESIGN.md                                                            |
| ------------ | ---------------------------------------------------------------------- | -------------------------------------------------------------------- |
| `ui/choice`  | The one checkbox or radio, with its text                               | [Checkboxes, radios, switches](DESIGN.md#checkboxes-radios-switches) |
| `ChoiceCard` | One answer of a choice among a few, as a card                          | [Checkboxes, radios, switches](DESIGN.md#checkboxes-radios-switches) |
| `ui/switch`  | A switch                                                               | [Checkboxes, radios, switches](DESIGN.md#checkboxes-radios-switches) |
| `SwitchRow`  | A setting as a row: label, help, one short line, the switch at the end | [Fields](DESIGN.md#fields)                                           |
| `Segmented`  | One of a few ways to show something                                    | [Tabs and switches](DESIGN.md#tabs-and-switches)                     |
| `Stepper`    | Previous and next through a row of things, with where one stands       | [Stepper](DESIGN.md#stepper)                                         |
| `Pagination` | The pages of a list or table                                           | [Lists](DESIGN.md#lists)                                             |
| `LoadMore`   | The end of a list that grows: "Mehr laden", or why it did not load     | [Lists](DESIGN.md#lists)                                             |
| `OrderList`  | A list to put in order: dragged, or moved with the arrows              | [Lists](DESIGN.md#lists)                                             |

### Chips and badges

| Component     | For                                                            | DESIGN.md                  |
| ------------- | -------------------------------------------------------------- | -------------------------- |
| `Chip`        | The one chip: a pill with an optional icon and a name          | [Chips](DESIGN.md#chips)   |
| `ChipRemove`  | The ✕ of a removable chip                                      | [Chips](DESIGN.md#chips)   |
| `TagChip`     | A tag as a chip in its colour, its path as tooltip             | [Chips](DESIGN.md#chips)   |
| `TagChips`    | A document's shown topic and tags                              | [Chips](DESIGN.md#chips)   |
| `GroupChips`  | The shown groups of a contact or type, outlined                | [Chips](DESIGN.md#chips)   |
| `ui/badge`    | A state or short fact as a pill in a tone; never a button      | [Badges](DESIGN.md#badges) |
| `StatusBadge` | A state as a badge with its icon and word                      | [Badges](DESIGN.md#badges) |
| `LaneBadge`   | A document's lane as a badge                                   | [Badges](DESIGN.md#badges) |
| `SidewaysRow` | A row of small things that stays one line and scrolls sideways | [Badges](DESIGN.md#badges) |
| `VolumeMeter` | How loud something is, as three rising bars, beside its words  | [Badges](DESIGN.md#badges) |
| `Meter`       | A share as a bar; not how far a task is                        | [Badges](DESIGN.md#badges) |

### Help and tooltips

| Component      | For                                                                        | DESIGN.md                                          |
| -------------- | -------------------------------------------------------------------------- | -------------------------------------------------- |
| `ui/tooltip`   | Every tooltip; one at a time                                               | [Help and tooltips](DESIGN.md#help-and-tooltips)   |
| `Tip`          | The app's tooltip on an element (button, name, bar), built when first used | [Help and tooltips](DESIGN.md#help-and-tooltips)   |
| `TipProps`     | Hands a `Tip`'s trigger props to an element that stands already            | [Help and tooltips](DESIGN.md#help-and-tooltips)   |
| `TipGroup`     | One tooltip for the options of a picker                                    | [Help and tooltips](DESIGN.md#help-and-tooltips)   |
| `TipOption`    | An option of a picker in a `TipGroup`                                      | [Help and tooltips](DESIGN.md#help-and-tooltips)   |
| `InfoTip`      | An info button with what it explains in a dark box                         | [Help and tooltips](DESIGN.md#help-and-tooltips)   |
| `InfoHint`     | A field's help behind the info button beside its label                     | [Help and tooltips](DESIGN.md#help-and-tooltips)   |
| `CutText`      | A text that may be cut off, in full as tooltip only when it is             | [Help and tooltips](DESIGN.md#help-and-tooltips)   |
| `ShortcutKeys` | The keys of a shortcut in place                                            | [Keyboard shortcuts](DESIGN.md#keyboard-shortcuts) |

### Cards, lists, tables, figures

| Component          | For                                                                | DESIGN.md                                                    |
| ------------------ | ------------------------------------------------------------------ | ------------------------------------------------------------ |
| `ui/card`          | Every card, its padding by size (`row`, `sm`, `md`, `lg`, `flush`) | [Cards](DESIGN.md#cards)                                     |
| `ui/table`         | Every table                                                        | [Tables](DESIGN.md#tables)                                   |
| `ui/separator`     | Every divider                                                      | [Radius, borders, shadows](DESIGN.md#radius-borders-shadows) |
| `DetailList`       | A few facts of one thing, each a label and a value                 | [Lists](DESIGN.md#lists)                                     |
| `ListRow`          | The row of an item in a column of cards                            | [Lists](DESIGN.md#lists)                                     |
| `FoldedGroup`      | Rows that rarely matter, folded away at the end of a card or list  | [Lists](DESIGN.md#lists)                                     |
| `SelectionBar`     | The bar of a list whose items are chosen many at once              | [Lists](DESIGN.md#lists)                                     |
| `SelectionMode`    | "Auswählen" beside a list: its selection mode on and off           | [Lists](DESIGN.md#lists)                                     |
| `SelectionChooser` | "Auswählen" of a selection bar: a page, every hit, none            | [Lists](DESIGN.md#lists)                                     |
| `StatTile`         | One figure with its word below                                     | [Cards](DESIGN.md#cards)                                     |
| `CodeBlock`        | Text of a machine: a prompt, a file, a template, a secret          | [Code blocks](DESIGN.md#code-blocks)                         |
| `ui/progress`      | How far a run on many has come                                     | [Lists](DESIGN.md#lists)                                     |
| `ui/chart`         | A chart, on the page "System" only                                 | [System page](DESIGN.md#system-page)                         |
| `Mark`             | The words a search found, marked in the text around them           | [Lists](DESIGN.md#lists)                                     |
| `SteadyText`       | A label whose weight changes with its state, at a steady width     | [Steady layout](DESIGN.md#steady-layout)                     |

### Dialogs and sheets

| Component         | For                                                                        | DESIGN.md                                                    |
| ----------------- | -------------------------------------------------------------------------- | ------------------------------------------------------------ |
| `ui/dialog`       | Every dialog                                                               | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors) |
| `ui/alert-dialog` | A question that needs an answer                                            | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors) |
| `ui/sheet`        | A sheet from the side or the bottom                                        | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors) |
| `ui/popover`      | Something that opens in place over the page                                | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors) |
| `ui/command`      | A search with its list, in a picker                                        | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors) |
| `FormDialog`      | A short form in a dialog: title, fields, footer                            | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors) |
| `EditorShell`     | The frame of an editor: a form in a dialog whose body scrolls              | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors) |
| `GuardedDialog`   | A dialog with a form: asks before it drops what was typed, and deletes     | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors) |
| `DialogFooter`    | The footer of a dialog with a form: "Abbrechen", the submit, deleting      | [Footers](DESIGN.md#footers)                                 |
| `DialogError`     | Why the action of a dialog with a form failed, beside its button           | [Footers](DESIGN.md#footers)                                 |
| `PhoneEditorBar`  | The bar on top of an editor on a phone                                     | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors) |
| `PhoneSheet`      | A sheet from the bottom on a phone                                         | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors) |
| `ConfirmDialog`   | Asks before a destructive action                                           | [Destructive actions](DESIGN.md#destructive-actions)         |
| `ConfirmFooter`   | The footer of a dialog that asks before an action                          | [Footers](DESIGN.md#footers)                                 |
| `ChangeDialog`    | "Was die Änderung bewirkt": what a change would do, asked in one window    | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors) |
| `SecretDialog`    | Shows a secret exactly once (token, webhook secret, recovery codes)        | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors) |
| `SecretField`     | A value to take over by hand, under its name, with a button that copies it | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors) |
| `PasswordDialog`  | Asks for the current password before a step that needs it                  | [Settings](DESIGN.md#settings)                               |
| `CodeDialog`      | Asks for one code of the authenticator or a recovery code                  | [Settings](DESIGN.md#settings)                               |

### Avatars and icons

| Component       | For                                                                  | DESIGN.md                                      |
| --------------- | -------------------------------------------------------------------- | ---------------------------------------------- |
| `ContactAvatar` | A contact's logo, round, or its initials                             | [Lists](DESIGN.md#lists)                       |
| `TypeAvatar`    | A document type at the start of its row, round as a contact's avatar | [Master data tabs](DESIGN.md#master-data-tabs) |
| `TypeIcon`      | The icon of a document type, if it has one                           | [Typography](DESIGN.md#typography)             |
| `LucideIcon`    | A Lucide icon by its name, loaded when shown                         | [Typography](DESIGN.md#typography)             |

### Documents, wherever they appear

| Component                   | For                                                                                    | DESIGN.md                                                    |
| --------------------------- | -------------------------------------------------------------------------------------- | ------------------------------------------------------------ |
| `Beam`                      | A document's pages in a sheet from the right                                           | [Beam](DESIGN.md#beam)                                       |
| `BeamTitle`                 | A document's title that opens it in the Beam                                           | [Beam](DESIGN.md#beam)                                       |
| `DocumentLink`              | The part of a card or row that opens a document (Beam or page)                         | [Beam](DESIGN.md#beam)                                       |
| `DocumentThumb`             | The preview of a document's first page, or its placeholder                             | [Document card](DESIGN.md#document-card)                     |
| `NamesLine`                 | A document's contact and type by name, with avatar, icon and date                      | [Lists](DESIGN.md#lists)                                     |
| `ProcessingProgress`        | How far a document's processing is, a segment per step                                 | [Inbox](DESIGN.md#inbox)                                     |
| `InboxMark`                 | "In the inbox" at a document of the archive that stands open there                     | [Inbox](DESIGN.md#inbox)                                     |
| `templates/ReferencePicker` | A document chosen by searching its words (a template's reference, a relation's target) | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors) |

## Parts of a feature

### Documents list, filters and lenses

| Component              | For                                                                   | DESIGN.md                                                          |
| ---------------------- | --------------------------------------------------------------------- | ------------------------------------------------------------------ |
| `DocumentCard`         | One document as a card of the grid                                    | [Document card](DESIGN.md#document-card)                           |
| `DocumentRow`          | One document as a row (the documents list, the inbox)                 | [Document card](DESIGN.md#document-card)                           |
| `DocumentStateMarks`   | Its resubmission, expired, hidden as badges of a row or a card        | [Resubmission and retention](DESIGN.md#resubmission-and-retention) |
| `DocumentRowMenu`      | "…" at a row of the documents list: open, resubmit, hide, trash       | [Resubmission and retention](DESIGN.md#resubmission-and-retention) |
| `CardFields`           | The fields a lens shows on a card                                     | [Document card](DESIGN.md#document-card)                           |
| `documents/GroupTitle` | The title of a group of documents, with count and sum (list, inbox)   | [Sums](DESIGN.md#sums)                                             |
| `documents/StreamView` | The documents in lanes by series                                      | [Lists](DESIGN.md#lists)                                           |
| `DocumentsBulkBar`     | The selection bar of the documents list                               | [Lists](DESIGN.md#lists)                                           |
| `BulkFieldDialog`      | "Feld setzen" on many documents                                       | [Lists](DESIGN.md#lists)                                           |
| `BulkTagsDialog`       | "Tags ändern" on many documents                                       | [Lists](DESIGN.md#lists)                                           |
| `BulkValueDialog`      | One value (contact, type, topic, space) set on many documents         | [Lists](DESIGN.md#lists)                                           |
| `BulkReprocessDialog`  | "Neu verarbeiten" for many documents                                  | [Lists](DESIGN.md#lists)                                           |
| `ReprocessFields`      | The fields of "Neu verarbeiten", for one document and for many        | [Lists](DESIGN.md#lists)                                           |
| `FilterPanel`          | The filters beside the list, or in a sheet on a phone                 | [Filter bar](DESIGN.md#filter-bar)                                 |
| `FilterSearch`         | One search over every value the filters know                          | [Filter bar](DESIGN.md#filter-bar)                                 |
| `FilterDialog`         | Every value of one kind of the filters                                | [Filter bar](DESIGN.md#filter-bar)                                 |
| `FilterValues`         | The values of a kind in that dialog, with counts                      | [Filter bar](DESIGN.md#filter-bar)                                 |
| `FilterConditions`     | The conditions of the filters in their dialog, as the rules have them | [Filter bar](DESIGN.md#filter-bar)                                 |
| `FacetChips`           | Values of the filters as chips                                        | [Filter bar](DESIGN.md#filter-bar)                                 |
| `ChosenFilterChip`     | A chosen value of the filters as the chip that lets it go             | [Filter bar](DESIGN.md#filter-bar)                                 |
| `ActiveFilters`        | What narrows the list, as chips, and a reset                          | [Filter bar](DESIGN.md#filter-bar)                                 |
| `PeriodFacet`          | The period of the document date: quick picks and a period             | [Filter bar](DESIGN.md#filter-bar)                                 |
| `Lenses`               | The user's lenses as links with their counts, and the trash           | [Lenses](DESIGN.md#lenses)                                         |
| `LensEditor`           | Add or change a lens                                                  | [Lenses](DESIGN.md#lenses)                                         |
| `LensOrder`            | Put the lenses in order                                               | [Lenses](DESIGN.md#lenses)                                         |
| `LensChanges`          | Keep the page's other filters in the lens, make a new one, or go back | [Lenses](DESIGN.md#lenses)                                         |

### Inbox and overview

| Component                  | For                                                           | DESIGN.md                                  |
| -------------------------- | ------------------------------------------------------------- | ------------------------------------------ |
| `InboxBulkBar`             | The selection bar of the inbox                                | [Inbox](DESIGN.md#inbox)                   |
| `InboxRow`                 | One document of the inbox, by where it stands                 | [Inbox](DESIGN.md#inbox)                   |
| `UploadDialog`             | Upload into the personal space, from the inbox                | [States](DESIGN.md#states)                 |
| `UploadSummary`            | What came of the uploads, until dismissed                     | [Lists](DESIGN.md#lists)                   |
| `SharedWaiting`            | Files shared with the app that are not uploaded yet           | [App](DESIGN.md#app)                       |
| `overview/Tile`            | A tile of the overview: name, icon, what waits, the way there | [Overview tiles](DESIGN.md#overview-tiles) |
| `overview/Figure`          | The big number of a tile and what it counts                   | [Overview tiles](DESIGN.md#overview-tiles) |
| `overview/InboxTile`       | The inbox on the overview                                     | [Overview tiles](DESIGN.md#overview-tiles) |
| `overview/SystemTile`      | The jobs on the overview                                      | [Overview tiles](DESIGN.md#overview-tiles) |
| `overview/IdentifiersTile` | The suggestions among the open identifiers (admins)           | [Overview tiles](DESIGN.md#overview-tiles) |
| `overview/ProposalsTile`   | The open proposals, by kind (who may create a kind)           | [Overview tiles](DESIGN.md#overview-tiles) |
| `overview/ExpectedSection` | The documents expected next                                   | [Overview tiles](DESIGN.md#overview-tiles) |

### Document view

| Component                         | For                                                                       | DESIGN.md                                                                          |
| --------------------------------- | ------------------------------------------------------------------------- | ---------------------------------------------------------------------------------- |
| `document/DocumentHeader`         | The head of the document view                                             | [Page frame](DESIGN.md#page-frame)                                                 |
| `document/DocumentBackLink`       | The way back from a document                                              | [Navigation between list and detail](DESIGN.md#navigation-between-list-and-detail) |
| `document/DocumentPlace`          | Where the document stands among those of its list, before and after       | [Navigation between list and detail](DESIGN.md#navigation-between-list-and-detail) |
| `ToTop`                           | Back to the top of a long page on a phone, with the page one is on        | [Radius, borders, shadows](DESIGN.md#radius-borders-shadows)                       |
| `document/PaneHead`               | The head of a pane of the document tab                                    | [Sticky heads](DESIGN.md#sticky-heads)                                             |
| `document/DocumentPages`          | A document's pages, the one way the view and the Beam show them           | [Beam](DESIGN.md#beam)                                                             |
| `PageViewer`                      | Pages side by side, zoomed                                                | [Beam](DESIGN.md#beam)                                                             |
| `PdfViewer`                       | A PDF's pages through PDF.js in the page viewer                           | [Beam](DESIGN.md#beam)                                                             |
| `document/PageImages`             | Page images in the viewer until the PDF exists                            | [Beam](DESIGN.md#beam)                                                             |
| `document/DocumentForm`           | The metadata of a document in its groups                                  | [Fields](DESIGN.md#fields)                                                         |
| `document/FieldGroup`             | A group of fields on a card of its own                                    | [Fields](DESIGN.md#fields)                                                         |
| `document/FieldShell`             | One field with what backs it, or what waits for a decision                | [What the signals propose](DESIGN.md#what-the-signals-propose)                     |
| `document/ComputedField`          | A template field in the form: locked, a click shows from what             | [Computed fields](DESIGN.md#computed-fields)                                       |
| `document/CandidateList`          | The values the signals proposed for an open field                         | [What the signals propose](DESIGN.md#what-the-signals-propose)                     |
| `document/ProposalState`          | Where a name proposed for the document stands: open or rejected           | [What the signals propose](DESIGN.md#what-the-signals-propose)                     |
| `document/ProposeDialog`          | "Kontakt vorschlagen": a new name for who may create it                   | [What the signals propose](DESIGN.md#what-the-signals-propose)                     |
| `document/CandidateSources`       | What each signal said about a value, as chips                             | [What the signals propose](DESIGN.md#what-the-signals-propose)                     |
| `document/SourceChip`             | Where a quote stands; a click shows the passage                           | [Chips](DESIGN.md#chips)                                                           |
| `document/SourcesInfo`            | Where a checked value comes from, behind an info icon                     | [Help and tooltips](DESIGN.md#help-and-tooltips)                                   |
| `document/FilingBox`              | Where the document lies and who sees it; the space check                  | [Inbox](DESIGN.md#inbox)                                                           |
| `document/RuleReviews`            | The reviews rules asked outside processing; confirming a green one        | [Inbox](DESIGN.md#inbox)                                                           |
| `document/ChangePreview`          | What saving the document's form would do                                  | [Lists](DESIGN.md#lists)                                                           |
| `document/ReceiptEdit`            | When the document came in, set anew                                       | [Fields](DESIGN.md#fields)                                                         |
| `document/DocumentFacts`          | The facts as a pane of the document tab                                   | [Lists](DESIGN.md#lists)                                                           |
| `document/FactsPanel`             | The facts beside the text                                                 | [Lists](DESIGN.md#lists)                                                           |
| `document/FactRows`               | What the text names, as rows                                              | [Lists](DESIGN.md#lists)                                                           |
| `document/FactAdd`                | A fact added by a person                                                  | [Fields](DESIGN.md#fields)                                                         |
| `document/FactDecide`             | A person's decision about one fact                                        | [Fields](DESIGN.md#fields)                                                         |
| `document/FactFields`             | The value and role fields of `FactAdd` and `FactDecide`                   | [Fields](DESIGN.md#fields)                                                         |
| `document/RelationsCard`          | The relations of the document, older and newer                            | [Lists](DESIGN.md#lists)                                                           |
| `document/SeriesBar`              | The document before and after it in its series, or the next due           | [Stepper](DESIGN.md#stepper)                                                       |
| `document/OriginCard`             | Where the document came from (mail, rule, sender)                         | [Lists](DESIGN.md#lists)                                                           |
| `document/TrashBanner`            | A document in the trash: why, until when; restore, delete for good        | [Trash](DESIGN.md#trash)                                                           |
| `document/HiddenBanner`           | A hidden document: since when, by whom; show it again                     | [Resubmission and retention](DESIGN.md#resubmission-and-retention)                 |
| `document/KeepingCard`            | Its resubmission and retention date, with where they come from            | [Resubmission and retention](DESIGN.md#resubmission-and-retention)                 |
| `document/MoveDialog`             | "Verschieben" of one document: into another space, or handed over         | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors)                       |
| `document/ReprocessDialog`        | "Neu verarbeiten" of one document: from which step, and with which model  | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors)                       |
| `document/DocumentResubmitDialog` | "Wiedervorlegen" of one document: asks for its rules, sets it and says so | [Resubmission and retention](DESIGN.md#resubmission-and-retention)                 |
| `document/ResubmitDialog`         | "Wiedervorlegen" and "Später": the day and a note                         | [Resubmission and retention](DESIGN.md#resubmission-and-retention)                 |
| `document/TrashTwin`              | Its file lies in the trash: take it in, restore the old one, discard      | [Trash](DESIGN.md#trash)                                                           |
| `document/DocumentText`           | What was read, as set, in a fixed-pitch font                              | [Typography](DESIGN.md#typography)                                                 |
| `document/DocumentFiles`          | The document's files as a passport                                        | [Lists](DESIGN.md#lists)                                                           |
| `document/DocumentVersions`       | The versions of the original                                              | [Glossary](DESIGN.md#glossary)                                                     |
| `document/VersionUpload`          | "Neue Fassung hochladen"                                                  | [Glossary](DESIGN.md#glossary)                                                     |
| `document/PageEditor`             | "PDF bearbeiten": the stack of pages to cut, turn and join                | [Page stack](DESIGN.md#page-stack)                                                 |
| `document/PageEditorOnDemand`     | The page editor, loaded when it first opens                               | [Page stack](DESIGN.md#page-stack)                                                 |
| `document/DocumentChoice`         | "Dokument aus Lekto wählen": a document whose pages join the stack        | [Page stack](DESIGN.md#page-stack)                                                 |
| `pages/PageTile`                  | A page of the stack to edit                                               | [Page stack](DESIGN.md#page-stack)                                                 |
| `pages/PageCut`                   | The gap between two pages of the stack, a toggle to cut there             | [Page stack](DESIGN.md#page-stack)                                                 |
| `pages/PageImage`                 | The image of a page, from the API or a file about to be uploaded          | [Page stack](DESIGN.md#page-stack)                                                 |
| `document/CodeThumb`              | A code as it stands on its page                                           | [Page stack](DESIGN.md#page-stack)                                                 |
| `document/SeparationDetails`      | The separation drawn: the stack, its parts and where they went            | [Glossary](DESIGN.md#glossary)                                                     |
| `document/SeparationRows`         | The rows of the separation step                                           | [Glossary](DESIGN.md#glossary)                                                     |
| `document/DocumentProcessing`     | The processing tab: summary, runs, steps                                  | [Processing tab](DESIGN.md#processing-tab)                                         |
| `document/ProcessingSummary`      | How the run went at a glance                                              | [Processing tab](DESIGN.md#processing-tab)                                         |
| `document/ProcessingBand`         | The run in one bar, by duration                                           | [Processing tab](DESIGN.md#processing-tab)                                         |
| `document/ProcessingRuns`         | The runs of a document, one to choose                                     | [Processing tab](DESIGN.md#processing-tab)                                         |
| `document/ProcessingGraph`        | The steps of a run on a desktop, phases as columns                        | [Processing tab](DESIGN.md#processing-tab)                                         |
| `document/ProcessingTimeline`     | The steps of a run on a narrower screen, on a line                        | [Processing tab](DESIGN.md#processing-tab)                                         |
| `document/StepCard`               | One step of a run as a card                                               | [Processing tab](DESIGN.md#processing-tab)                                         |
| `document/StepDetails`            | What a step did in one entry of the log, drawn                            | [Processing tab](DESIGN.md#processing-tab)                                         |
| `document/StepEntries`            | What a step did in the run shown, per entry                               | [Processing tab](DESIGN.md#processing-tab)                                         |
| `document/SignalMatrix`           | "Wer hat was erkannt?": per property what each signal said                | [Processing tab](DESIGN.md#processing-tab)                                         |
| `document/SignalSummary`          | What a signal said in one run                                             | [Processing tab](DESIGN.md#processing-tab)                                         |
| `document/PromptDialog`           | The prompt of a model call and its answer                                 | [Processing tab](DESIGN.md#processing-tab)                                         |
| `document/TokenInfo`              | The token figures of a model call, behind an info icon                    | [Processing tab](DESIGN.md#processing-tab)                                         |

### Master data

| Component              | For                                                                     | DESIGN.md                                                    |
| ---------------------- | ----------------------------------------------------------------------- | ------------------------------------------------------------ |
| `MasterDataList`       | Contacts or document types as a list                                    | [Master data tabs](DESIGN.md#master-data-tabs)               |
| `MasterPages`          | One page of a master data list at a time                                | [Master data tabs](DESIGN.md#master-data-tabs)               |
| `MasterItemRow`        | The row of a contact, a type or a field: name, chips, what it holds     | [Master data tabs](DESIGN.md#master-data-tabs)               |
| `MasterRow`            | A row of a master data list                                             | [Master data tabs](DESIGN.md#master-data-tabs)               |
| `PanelState`           | A panel's problem (above what was read), loading or nothing to list     | [States](DESIGN.md#states)                                   |
| `FactLine`             | What else an item holds, in one line                                    | [Master data tabs](DESIGN.md#master-data-tabs)               |
| `UsageCount`           | How often an item is used, a link to where                              | [Master data tabs](DESIGN.md#master-data-tabs)               |
| `FieldTypeTile`        | A field's data type at the start of its row                             | [Master data tabs](DESIGN.md#master-data-tabs)               |
| `FieldsPanel`          | The field definitions in their order                                    | [Master data tabs](DESIGN.md#master-data-tabs)               |
| `FieldDialog`          | Add or change a field definition                                        | [Master data tabs](DESIGN.md#master-data-tabs)               |
| `FieldValuesTab`       | The tab "Werte" of a field's editor                                     | [Master data tabs](DESIGN.md#master-data-tabs)               |
| `ComputedValuesTab`    | The tab "Werte" of a template field's editor: what Lekto computed       | [Master data tabs](DESIGN.md#master-data-tabs)               |
| `ComputedBadge`        | The mark "berechnet" of a field Lekto computes                          | [Computed fields](DESIGN.md#computed-fields)                 |
| `VerdictBar`           | What people made of a field's read values, as one bar                   | [Master data tabs](DESIGN.md#master-data-tabs)               |
| `TagsPanel`            | Every kind of tag in one place                                          | [Master data tabs](DESIGN.md#master-data-tabs)               |
| `IdentifiersPanel`     | The tab "Kennungen": identifiers no person has                          | [Master data tabs](DESIGN.md#master-data-tabs)               |
| `ProposalsPanel`       | The tab "Vorschläge": names proposed by who may not create them         | [Master data tabs](DESIGN.md#master-data-tabs)               |
| `RejectProposalDialog` | Rejecting a proposal, with a note for who proposed it                   | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors) |
| `IdentifiersEditor`    | Identifiers, one line each under their kind (a contact's, a user's own) | [Lists](DESIGN.md#lists)                                     |
| `OpenIdentifierDialog` | An open identifier opened from the list                                 | [Lists](DESIGN.md#lists)                                     |
| `AdviceBadge`          | What the documents of an open identifier recommend                      | [Lists](DESIGN.md#lists)                                     |
| `AssignmentList`       | What belongs to an item, out of many: rows and a search to add          | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors) |
| `MasterDataDialog`     | Create or change a contact, document type or tag                        | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors) |
| `MasterDataDialogHost` | The master data dialogs, for every page                                 | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors) |
| `MasterDataCreate`     | A dialog that makes a contact, type or tag for a picker                 | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors) |
| `ContactLogoEditor`    | A contact's logo in its dialog: upload, remove, fetch                   | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors) |

### Presets

| Component                      | For                                                                  | DESIGN.md                    |
| ------------------------------ | -------------------------------------------------------------------- | ---------------------------- |
| `presets/PresetImportDialog`   | Take things from lekto-presets or pasted YAML: choose, preview, take | [Presets](DESIGN.md#presets) |
| `presets/PresetImportOnDemand` | `PresetImportDialog`, loaded when it first opens                     | [Presets](DESIGN.md#presets) |
| `presets/PresetNewMenu`        | "Neu ▾" of a kind: empty, from lekto-presets, from YAML              | [Presets](DESIGN.md#presets) |
| `presets/PresetCatalog`        | The presets of lekto-presets to choose from                          | [Presets](DESIGN.md#presets) |
| `presets/PresetPaste`          | YAML to paste, drop or choose as a file                              | [Presets](DESIGN.md#presets) |
| `presets/PresetPreview`        | What a preset does here, per kind, and what it refers to             | [Presets](DESIGN.md#presets) |
| `presets/PresetThingRow`       | One thing of a preset, a row that opens: target, differences         | [Presets](DESIGN.md#presets) |
| `presets/PresetReferenceRow`   | One thing a preset refers to, assigned to one here                   | [Presets](DESIGN.md#presets) |
| `presets/PresetTargetPicker`   | The thing here a preset's thing maps to                              | [Presets](DESIGN.md#presets) |
| `presets/PresetExportButton`   | "Exportieren" in an editor's head                                    | [Presets](DESIGN.md#presets) |
| `presets/PresetExportDialog`   | The YAML of a thing to download or copy                              | [Presets](DESIGN.md#presets) |

### Rules and templates

| Component                  | For                                                                  | DESIGN.md                                                    |
| -------------------------- | -------------------------------------------------------------------- | ------------------------------------------------------------ |
| `rules/RuleBuilder`        | The form of a document rule                                          | [Intake channels](DESIGN.md#intake-channels)                 |
| `rules/MailRuleForm`       | The editor of a mail rule                                            | [Intake channels](DESIGN.md#intake-channels)                 |
| `rules/ChannelRulePage`    | The page of a mail or folder rule's editor                           | [Intake channels](DESIGN.md#intake-channels)                 |
| `rules/RuleFormHead`       | The head of a rule's editor: name and priority                       | [Intake channels](DESIGN.md#intake-channels)                 |
| `rules/RuleChannelSelect`  | The mailbox or folder of a rule; a stored rule keeps it              | [Intake channels](DESIGN.md#intake-channels)                 |
| `rules/RuleFormFoot`       | The foot of a rule's editor                                          | [Footers](DESIGN.md#footers)                                 |
| `rules/ConditionGroup`     | A group of conditions: and/or, turned around, subgroups              | [Intake channels](DESIGN.md#intake-channels)                 |
| `rules/ConditionRow`       | One condition: field, comparison, value                              | [Intake channels](DESIGN.md#intake-channels)                 |
| `rules/ModeSelect`         | All of the conditions, or at least one                               | [Intake channels](DESIGN.md#intake-channels)                 |
| `rules/ActionRow`          | One step: an action, a webhook, or a condition                       | [Intake channels](DESIGN.md#intake-channels)                 |
| `rules/DateTrigger`        | The date a rule runs on, or a retention period: base, shift, end     | [Intake channels](DESIGN.md#intake-channels)                 |
| `rules/AddActionMenu`      | "Aktion hinzufügen"                                                  | [Intake channels](DESIGN.md#intake-channels)                 |
| `rules/RuleRow`            | A row of a rule's conditions or actions, with moving it              | [Intake channels](DESIGN.md#intake-channels)                 |
| `rules/RowButtons`         | The buttons of a row or group of a rule: up, down, remove            | [Intake channels](DESIGN.md#intake-channels)                 |
| `rules/ValueInput`         | One value of a field in its JSON form                                | [Fields](DESIGN.md#fields)                                   |
| `rules/MailValueInput`     | The value of what a mail was marked with                             | [Intake channels](DESIGN.md#intake-channels)                 |
| `rules/RuleView`           | A document rule to read                                              | [Intake channels](DESIGN.md#intake-channels)                 |
| `rules/ChannelRuleView`    | A mail or folder rule to read                                        | [Intake channels](DESIGN.md#intake-channels)                 |
| `rules/ChannelRuleDetail`  | The page of a mail or folder rule                                    | [Intake channels](DESIGN.md#intake-channels)                 |
| `rules/ChannelRuleApply`   | The dry run of a mail or folder rule                                 | [Intake channels](DESIGN.md#intake-channels)                 |
| `rules/ConditionTree`      | The conditions of a rule to read                                     | [Intake channels](DESIGN.md#intake-channels)                 |
| `rules/RuleHeader`         | The head of a rule's page                                            | [Intake channels](DESIGN.md#intake-channels)                 |
| `rules/RuleListRow`        | The row of a rule in a list                                          | [Intake channels](DESIGN.md#intake-channels)                 |
| `rules/ChannelRulesList`   | The rules of a kind of channel, one section per channel              | [Intake channels](DESIGN.md#intake-channels)                 |
| `rules/ChannelDryRun`      | The groups and the bar of a channel rule's dry run                   | [Intake channels](DESIGN.md#intake-channels)                 |
| `rules/RuleTakerRows`      | "Für" and "In Space ablegen" of a channel rule                       | [Intake channels](DESIGN.md#intake-channels)                 |
| `rules/FolderRuleForm`     | The editor of a folder rule                                          | [Intake channels](DESIGN.md#intake-channels)                 |
| `rules/RuleSwitch`         | The switch of a rule                                                 | [Intake channels](DESIGN.md#intake-channels)                 |
| `rules/DryRunGroup`        | A group of a rule's dry run                                          | [Intake channels](DESIGN.md#intake-channels)                 |
| `rules/RuleApply`          | The dry run of a document rule, and applying it                      | [Lists](DESIGN.md#lists)                                     |
| `rules/RuleApplyBar`       | The bar of a rule's dry run                                          | [Lists](DESIGN.md#lists)                                     |
| `rules/RuleEffects`        | What a rule does to a document (also in a document's change preview) | [Lists](DESIGN.md#lists)                                     |
| `rules/RuleEffectChange`   | One change a rule makes, as the head of a dry run's group says it    | [Lists](DESIGN.md#lists)                                     |
| `rules/TitlePatternBadge`  | The rule of a document type's title pattern, as a badge              | [Badges](DESIGN.md#badges)                                   |
| `templates/TemplateInput`  | A Liquid template in a small field (rules, title patterns, webhooks) | [Fields](DESIGN.md#fields)                                   |
| `templates/TemplateEditor` | The template editor, from the right                                  | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors) |
| `templates/PreviewLine`    | What a template gives with a document, or why nothing                | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors) |
| `templates/CodeEditor`     | The editor of a template, loaded on first use                        | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors) |
| `templates/TemplateText`   | A template as coloured text                                          | [Typography](DESIGN.md#typography)                           |

### System, intake and webhooks

| Component                     | For                                                    | DESIGN.md                                    |
| ----------------------------- | ------------------------------------------------------ | -------------------------------------------- |
| `system/JobsTab`              | The tab "Jobs"                                         | [System page](DESIGN.md#system-page)         |
| `system/MaintenanceDialog`    | The maintenance, for admins                            | [System page](DESIGN.md#system-page)         |
| `system/AutomationTab`        | The tab "Automatisierung"                              | [System page](DESIGN.md#system-page)         |
| `system/DecidedViaChoice`     | Which decisions the numbers of "Automatisierung" count | [System page](DESIGN.md#system-page)         |
| `system/ChartTable`           | The values of a chart as a table, folded away below it | [System page](DESIGN.md#system-page)         |
| `system/ClassifierTab`        | The tab "Klassifikator"                                | [System page](DESIGN.md#system-page)         |
| `system/HolderEvaluationCard` | The holders against the decisions at the contacts      | [System page](DESIGN.md#system-page)         |
| `system/HolderCasesDialog`    | The decisions behind one number of that evaluation     | [System page](DESIGN.md#system-page)         |
| `system/SearchTab`            | The tab "Suchindex"                                    | [System page](DESIGN.md#system-page)         |
| `system/ConfigurationTab`     | The tab "Konfiguration", for admins                    | [System page](DESIGN.md#system-page)         |
| `system/UpdateNotice`         | A newer Lekto is out, for admins                       | [System page](DESIGN.md#system-page)         |
| `system/IntakeTab`            | The tab "Eingangskanäle": mailboxes and folders        | [Intake channels](DESIGN.md#intake-channels) |
| `system/ChannelSection`       | One kind of intake channel in that tab                 | [Intake channels](DESIGN.md#intake-channels) |
| `system/ChannelStatus`        | The state of a channel's runs                          | [Intake channels](DESIGN.md#intake-channels) |
| `system/ChannelLines`         | What a channel says under its name                     | [Intake channels](DESIGN.md#intake-channels) |
| `system/ChannelHead`          | The head of a channel's page                           | [Intake channels](DESIGN.md#intake-channels) |
| `system/ChannelLogBar`        | What stands over a channel's log                       | [Intake channels](DESIGN.md#intake-channels) |
| `system/MailboxDialog`        | The dialog of a mailbox                                | [Intake channels](DESIGN.md#intake-channels) |
| `system/FolderDialog`         | The dialog of an intake folder                         | [Intake channels](DESIGN.md#intake-channels) |
| `system/ChannelSchedule`      | How often and the fallback, in a channel's dialog      | [Intake channels](DESIGN.md#intake-channels) |
| `LogCard`                     | The log of a webhook or a channel, page by page        | [Intake channels](DESIGN.md#intake-channels) |
| `WebhookForm`                 | The form of a webhook                                  | [Intake channels](DESIGN.md#intake-channels) |
| `WebhookMarks`                | What stands out about a webhook, beside its name       | [Intake channels](DESIGN.md#intake-channels) |

### Settings, account, spaces, users

| Component               | For                                                                               | DESIGN.md                                                    |
| ----------------------- | --------------------------------------------------------------------------------- | ------------------------------------------------------------ |
| `ProfileForm`           | A user's profile                                                                  | [Settings](DESIGN.md#settings)                               |
| `PasswordCard`          | Changing the password                                                             | [Settings](DESIGN.md#settings)                               |
| `TotpCard`              | The second factor                                                                 | [Settings](DESIGN.md#settings)                               |
| `TokensCard`            | API tokens                                                                        | [Settings](DESIGN.md#settings)                               |
| `NotificationsCard`     | Notifications of this device                                                      | [App](DESIGN.md#app)                                         |
| `ShortcutCard`          | The shortcut "An Lekto senden" on Apple devices                                   | [App](DESIGN.md#app)                                         |
| `KeyboardShortcutsCard` | Whether the shortcuts of a single key are on                                      | [Keyboard shortcuts](DESIGN.md#keyboard-shortcuts)           |
| `GlobalShortcuts`       | The shortcuts of every page                                                       | [Keyboard shortcuts](DESIGN.md#keyboard-shortcuts)           |
| `ShortcutsDialog`       | Every shortcut by area                                                            | [Keyboard shortcuts](DESIGN.md#keyboard-shortcuts)           |
| `LanguageMenu`          | The language as a menu, on the sign-in page                                       | [Navigation](DESIGN.md#navigation)                           |
| `LanguageChoices`       | The languages as a group of a menu (the header, the sign-in page)                 | [Navigation](DESIGN.md#navigation)                           |
| `ThemeMenu`             | The theme as a menu, on the sign-in page                                          | [Navigation](DESIGN.md#navigation)                           |
| `ThemeChoices`          | Light, dark or as the system, as a group of a menu (the header, the sign-in page) | [Navigation](DESIGN.md#navigation)                           |
| `SpaceDialog`           | Create or change a space                                                          | [Dialogs, sheets, editors](DESIGN.md#dialogs-sheets-editors) |
| `SpaceMembers`          | Who is in a space                                                                 | [Lists](DESIGN.md#lists)                                     |
| `UserManage`            | Everything an admin does with one account                                         | [Settings](DESIGN.md#settings)                               |
| `RoleDialog`            | A role: what it gives beyond the spaces, and who has it                           | [Settings](DESIGN.md#settings)                               |
| `UserDeleteDialog`      | Deleting a user and deciding on their spaces                                      | [Destructive actions](DESIGN.md#destructive-actions)         |
