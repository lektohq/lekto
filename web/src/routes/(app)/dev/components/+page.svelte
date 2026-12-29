<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-routes.md`.
	import { BulkRun } from '#lib/bulk.svelte.ts';
	import InboxIcon from '@lucide/svelte/icons/inbox';
	import LayoutGrid from '@lucide/svelte/icons/layout-grid';
	import List from '@lucide/svelte/icons/list';
	import Pencil from '@lucide/svelte/icons/pencil';
	import Plus from '@lucide/svelte/icons/plus';
	import Tag from '@lucide/svelte/icons/tag';
	import Trash2 from '@lucide/svelte/icons/trash-2';
	import TriangleAlert from '@lucide/svelte/icons/triangle-exclamation-point';
	import Upload from '@lucide/svelte/icons/upload';
	import { toast } from 'svelte-sonner';
	import ChangeDialog from '#lib/components/ChangeDialog.svelte';
	import FieldShell from '#lib/components/document/FieldShell.svelte';
	import HiddenBanner from '#lib/components/document/HiddenBanner.svelte';
	import KeepingCard from '#lib/components/document/KeepingCard.svelte';
	import ResubmitDialog from '#lib/components/document/ResubmitDialog.svelte';
	import TrashBanner from '#lib/components/document/TrashBanner.svelte';
	import TrashTwin from '#lib/components/document/TrashTwin.svelte';
	import CodeBlock from '#lib/components/CodeBlock.svelte';
	import DateTrigger from '#lib/components/rules/DateTrigger.svelte';
	import RuleChannelSelect from '#lib/components/rules/RuleChannelSelect.svelte';
	import DocumentRowMenu from '#lib/components/DocumentRowMenu.svelte';
	import DocumentStateMarks from '#lib/components/DocumentStateMarks.svelte';
	import EditButton from '#lib/components/EditButton.svelte';
	import ListRow from '#lib/components/ListRow.svelte';
	import InfoHint from '#lib/components/InfoHint.svelte';
	import Lenses from '#lib/components/Lenses.svelte';
	import OrderList from '#lib/components/OrderList.svelte';
	import Logo from '#lib/components/Logo.svelte';
	import SecretField from '#lib/components/SecretField.svelte';
	import SidewaysRow from '#lib/components/SidewaysRow.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import SwitchRow from '#lib/components/SwitchRow.svelte';
	import TagChip from '#lib/components/TagChip.svelte';
	import ToTop from '#lib/components/ToTop.svelte';
	import GroupTitle from '#lib/components/documents/GroupTitle.svelte';
	import PageCut from '#lib/components/pages/PageCut.svelte';
	import PageTile from '#lib/components/pages/PageTile.svelte';
	import DryRunGroup from '#lib/components/rules/DryRunGroup.svelte';
	import RuleSwitch from '#lib/components/rules/RuleSwitch.svelte';
	import { Progress } from '#lib/components/ui/progress/index.ts';
	import { DAY_MS } from '#lib/dates.ts';
	import type { Lens } from '#lib/lenses.ts';
	import StatTile from '#lib/components/StatTile.svelte';
	import AlertDot from '#lib/components/AlertDot.svelte';
	import BeamTitle from '#lib/components/BeamTitle.svelte';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import ContactAvatar from '#lib/components/ContactAvatar.svelte';
	import LoadMore from '#lib/components/LoadMore.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import OnDemand from '#lib/components/OnDemand.svelte';
	import PanelState from '#lib/components/PanelState.svelte';
	import { PartGone } from '#lib/errors.ts';
	import MasterItemRow from '#lib/components/MasterItemRow.svelte';
	import MasterRow from '#lib/components/MasterRow.svelte';
	import TypeAvatar from '#lib/components/TypeAvatar.svelte';
	import FieldTypeTile from '#lib/components/FieldTypeTile.svelte';
	import BulkFieldDialog from '#lib/components/BulkFieldDialog.svelte';
	import FieldValuesTab from '#lib/components/FieldValuesTab.svelte';
	import VerdictBar from '#lib/components/VerdictBar.svelte';
	import { bulkDocuments } from '#lib/bulk.ts';
	import { FIELD_TYPES, type FieldType } from '#lib/fields.ts';
	import Pagination from '#lib/components/Pagination.svelte';
	import Chip from '#lib/components/Chip.svelte';
	import ChipRemove from '#lib/components/ChipRemove.svelte';
	import ChipInput from '#lib/components/ChipInput.svelte';
	import ColorPicker from '#lib/components/ColorPicker.svelte';
	import DetailList from '#lib/components/DetailList.svelte';
	import ChangePreview from '#lib/components/document/ChangePreview.svelte';
	import DocumentRow from '#lib/components/DocumentRow.svelte';
	import EditorShell from '#lib/components/EditorShell.svelte';
	import HintLabel from '#lib/components/HintLabel.svelte';
	import IconPicker from '#lib/components/IconPicker.svelte';
	import PeriodInput from '#lib/components/PeriodInput.svelte';
	import PhoneSheet from '#lib/components/PhoneSheet.svelte';
	import SortMenu from '#lib/components/SortMenu.svelte';
	import TagPicker from '#lib/components/TagPicker.svelte';
	import { BASE } from '#lib/base.ts';
	import type { components } from '#lib/api/schema.ts';
	import { MASTER_LIMITS } from '#lib/masterdata-api.ts';
	import MultiPicker from '#lib/components/MultiPicker.svelte';
	import SearchField from '#lib/components/SearchField.svelte';
	import KeyHint from '#lib/components/KeyHint.svelte';
	import ShortcutKeys from '#lib/components/ShortcutKeys.svelte';
	import ShortcutTip from '#lib/components/ShortcutTip.svelte';
	import { SHORTCUTS } from '#lib/shortcuts.ts';
	import SecretDialog from '#lib/components/SecretDialog.svelte';
	import DateInput from '#lib/components/DateInput.svelte';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import FoldedGroup from '#lib/components/FoldedGroup.svelte';
	import FilterDialog from '#lib/components/FilterDialog.svelte';
	import FilterValues from '#lib/components/FilterValues.svelte';
	import CandidateList from '#lib/components/document/CandidateList.svelte';
	import ProposalState from '#lib/components/document/ProposalState.svelte';
	import type { Proposal } from '#lib/proposals.ts';
	import type { Candidate } from '#lib/candidates.ts';
	import FilterSearch from '#lib/components/FilterSearch.svelte';
	import ChosenFilterChip from '#lib/components/ChosenFilterChip.svelte';
	import FilterConditions from '#lib/components/FilterConditions.svelte';
	import ConditionRow from '#lib/components/rules/ConditionRow.svelte';
	import { dropChip, filterChips } from '#lib/filter-chips.ts';
	import { asRule, FILTER_CONDITION_FIELDS, type FilterNode } from '#lib/filter-tree.ts';
	import { PagedList } from '#lib/paging.svelte.ts';
	import { newPeriod } from '#lib/resubmission.ts';
	import { dateToApi, newCondition } from '#lib/rules/model.ts';
	import { valuesByKind } from '#lib/filter-values.ts';
	import { LEFT_OUT, NO_FILTERS, stepped, type Filters } from '#lib/filters.ts';
	import type { FieldDefinition, Lookup } from '#lib/masterdata.svelte.ts';
	import FormDialog from '#lib/components/FormDialog.svelte';
	import PasswordDialog from '#lib/components/PasswordDialog.svelte';
	import ChartTable from '#lib/components/system/ChartTable.svelte';
	import DecidedViaChoice from '#lib/components/system/DecidedViaChoice.svelte';
	import { monthLabel } from '#lib/system.ts';
	import type { DecidedVia } from '#lib/decided-via.ts';
	import IconButton from '#lib/components/IconButton.svelte';
	import IdentifiersEditor from '#lib/components/IdentifiersEditor.svelte';
	import InfoTip from '#lib/components/InfoTip.svelte';
	import CutText from '#lib/components/CutText.svelte';
	import Tip from '#lib/components/Tip.svelte';
	import TipGroup from '#lib/components/TipGroup.svelte';
	import TipOption from '#lib/components/TipOption.svelte';
	import LaneBadge from '#lib/components/LaneBadge.svelte';
	import ComputedBadge from '#lib/components/ComputedBadge.svelte';
	import Loading from '#lib/components/Loading.svelte';
	import Figure from '#lib/components/overview/Figure.svelte';
	import Tile from '#lib/components/overview/Tile.svelte';
	import SearchSelect from '#lib/components/SearchSelect.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import Select from '#lib/components/Select.svelte';
	import InboxBulkBar from '#lib/components/InboxBulkBar.svelte';
	import SelectionBar from '#lib/components/SelectionBar.svelte';
	import SelectionChooser from '#lib/components/SelectionChooser.svelte';
	import * as DropdownMenu from '#lib/components/ui/dropdown-menu/index.ts';
	import TabBar from '#lib/components/TabBar.svelte';
	import Eyebrow from '#lib/components/page/Eyebrow.svelte';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import SectionTitle from '#lib/components/page/SectionTitle.svelte';
	import Stepper from '#lib/components/Stepper.svelte';
	import Meter from '#lib/components/Meter.svelte';
	import VolumeMeter from '#lib/components/VolumeMeter.svelte';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import { Choice } from '#lib/components/ui/choice/index.ts';
	import ChoiceCard from '#lib/components/ChoiceCard.svelte';
	import * as Dialog from '#lib/components/ui/dialog/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import { Skeleton } from '#lib/components/ui/skeleton/index.ts';
	import { Switch } from '#lib/components/ui/switch/index.ts';
	import * as Table from '#lib/components/ui/table/index.ts';
	import { Textarea } from '#lib/components/ui/textarea/index.ts';
	import { formatDate, formatMoney, formatNumber } from '#lib/i18n.ts';
	import { type IdentifierRow, namingKinds, row } from '#lib/identifiers.ts';
	import { m } from '#lib/paraglide/messages.js';
	import FieldDialog from '#lib/components/FieldDialog.svelte';
	import MasterDataDialog from '#lib/components/MasterDataDialog.svelte';
	import RoleDialog from '#lib/components/RoleDialog.svelte';
	import PresetCatalog from '#lib/components/presets/PresetCatalog.svelte';
	import PresetExportButton from '#lib/components/presets/PresetExportButton.svelte';
	import PresetExportDialog from '#lib/components/presets/PresetExportDialog.svelte';
	import PresetImportDialog from '#lib/components/presets/PresetImportDialog.svelte';
	import PresetNewMenu from '#lib/components/presets/PresetNewMenu.svelte';
	import PresetPaste from '#lib/components/presets/PresetPaste.svelte';
	import PresetPreview from '#lib/components/presets/PresetPreview.svelte';
	import PresetReferenceRow from '#lib/components/presets/PresetReferenceRow.svelte';
	import PresetTargetPicker from '#lib/components/presets/PresetTargetPicker.svelte';
	import PresetThingRow from '#lib/components/presets/PresetThingRow.svelte';
	import {
		Decisions,
		type PresetEntry,
		type PresetLookup,
		type PresetPreview as PresetPreviewOut,
		type PresetThing
	} from '#lib/presets.ts';
	import type { Tone } from '#lib/tones.ts';

	// The living style guide of web/DESIGN.md: every component of the design system in its
	// variants and sizes, as the pages use them. Names of variants are shown as the code spells
	// them; sample data, not translated, stands for user content.
	// A page of a log and a question before deleting, to see them here.
	let page = $state(2);
	let size = $state(25);
	// A list that always has another page.
	const growing = new PagedList<number>(async (after) => ({ items: [1], next: after }));
	growing.next = 1;
	let confirming = $state(false);

	const rows = [
		{ title: 'Stadtwerke · Abschlag', date: new Date(2026, 9, 1), lane: 'green' as const },
		{ title: 'Hausrat · Beitrag 2027', date: new Date(2026, 8, 28), lane: 'yellow' as const },
		{ title: 'Finanzamt · Bescheid', date: new Date(2026, 8, 19), lane: 'red' as const },
		{ title: 'scan_0042.pdf', date: new Date(2026, 9, 8), lane: null }
	];
	const SAMPLE_RESUBMISSION = {
		day: '2026-01-15',
		note: '',
		set_at: '2026-01-08T09:00:00Z',
		set_by: null,
		rule_id: null
	};
	const SAMPLE_RETENTION = {
		until: null,
		kept_for_good: false,
		origin: 'manual' as const,
		source_id: null,
		set_by: null,
		set_at: null
	};
	const SAMPLE_HIDDEN = {
		since: '2026-01-08T09:00:00Z',
		by: null,
		rule_id: null,
		rule_version: null
	};
	const SAMPLE_TRASH = {
		trashed_at: '2026-01-08T09:00:00Z',
		trashed_by: null,
		reason: 'deleted' as const,
		merged_into: null,
		split_into: [],
		purge_at: '2026-02-07T09:00:00Z'
	};
	// What the card of resubmission and retention reads from the API, as it stands: an editor's
	// with a rule and a period, a reader's, and one whose document is not done yet.
	const SAMPLE_KEPT = {
		until: '2036-12-31',
		kept_for_good: false,
		origin: 'document_type' as const,
		source_id: 'sample-type',
		set_by: null,
		set_at: null
	};
	const SAMPLE_KEEPING = {
		resubmission: {
			resubmission: { ...SAMPLE_RESUBMISSION, note: m.dev_sample_text() },
			rules: [{ id: 'sample-rule', name: m.dev_sample_document() }]
		},
		retention: {
			retention: SAMPLE_KEPT,
			done: true,
			sources: [
				{
					origin: 'document_type' as const,
					source_id: 'sample-type',
					period: dateToApi(newPeriod()),
					until: '2036-12-31',
					kept_for_good: false
				}
			]
		}
	};
	const SAMPLE_WAITING = {
		resubmission: { resubmission: null, rules: [] },
		retention: { retention: null, done: false, sources: [] }
	};
	let resubmitting = $state<'one' | 'many' | 'none' | null>(null);
	let keepingPeriod = $state(newPeriod());
	const BUTTONS = ['default', 'secondary', 'outline', 'ghost', 'destructive', 'link'] as const;
	const TONES: Tone[] = ['green', 'yellow', 'red', 'running', 'muted', 'note', 'primary'];
	const CHIPS = ['neutral', 'outline', 'selected', 'add'] as const;
	const CARDS = ['row', 'sm', 'md', 'lg', 'flush'] as const;
	// Fields that hold several values or search.
	let words = $state('');
	let secret = $state<string | null>(null);
	// The rest of the parts, each once (web/DESIGN.md, Principle 1: every part has its sample).
	type SampleTag = components['schemas']['TagOut'];
	const TAGS: SampleTag[] = ['Haushalt', 'Versicherung', 'Steuer'].map((name, index) => ({
		id: `tag-${index}`,
		name,
		created_at: '2026-10-01T08:00:00Z',
		scope: 'document',
		parent_id: null,
		path: [name],
		assignment: 'auto',
		shown: true,
		icon: null,
		color: null,
		closed_at: null,
		closed: false,
		retention: null,
		document_count: null,
		contact_count: null,
		document_type_count: null
	}));
	let tagIds = $state<string[]>(['tag-0']);
	let color = $state<string | null>(null);
	let icon = $state<string | null>(null);
	let period = $state({ start: '2026-09-01', end: '2026-09-30' });
	let sort = $state('date');
	const SORTS = [
		{ value: 'date', label: m.dev_sample_table_date() },
		{ value: 'title', label: m.dev_sample_table_title() }
	];
	let sheet = $state(false);
	let editing = $state(false);
	// Presets (web/DESIGN.md, "Presets"): the catalog, YAML, a preview and its parts.
	const PRESET_ENTRIES: PresetEntry[] = [
		{
			path: 'de/rechnung.yaml',
			language: 'de',
			kind: 'document_type',
			name: 'Rechnung',
			description: 'Eine Rechnung mit Betrag und Fälligkeit.',
			things: [
				{ kind: 'document_type', name: 'Rechnung' },
				{ kind: 'field', name: 'Rechnungsbetrag' }
			],
			placeholders: [],
			exists: true
		},
		{
			path: 'de/abschlag.yaml',
			language: 'de',
			kind: 'rule',
			name: 'Abschlag zuordnen',
			description: null,
			things: [{ kind: 'rule', name: 'Abschlag zuordnen' }],
			placeholders: [{ kind: 'contact', name: 'Stadtwerke' }],
			exists: false
		}
	];
	let presetChosen = $state<string[]>(['de/rechnung.yaml']);
	let presetYaml = $state('');
	const PRESET_THING = {
		line: 1,
		file: null,
		existing_id: null,
		differences: [],
		here: null,
		skipped: [],
		needs: [],
		refused: null,
		overwrite: false,
		in_preset: true
	};
	const PRESET_PREVIEW: PresetPreviewOut = {
		things: [
			{
				...PRESET_THING,
				kind: 'document_type',
				name: 'Rechnung',
				target: 'existing',
				status: 'different',
				existing_id: 's3',
				differences: ['description'],
				settings: { description: 'Eine Rechnung mit Betrag und Fälligkeit.' },
				here: { description: 'Rechnungen' }
			},
			{
				...PRESET_THING,
				kind: 'field',
				name: 'Rechnungsbetrag',
				line: 4,
				target: 'create',
				status: 'new',
				settings: { data_type: 'amount' },
				needs: [{ kind: 'document_type', name: 'Rechnung' }]
			}
		],
		references: [
			{
				kind: 'contact',
				name: 'Stadtwerke',
				placeholder: true,
				existing_id: null,
				target: 'map',
				id: 's1'
			}
		],
		notes: []
	};
	// A thing that needs one nobody assigned.
	const PRESET_REFUSED: PresetThing = {
		...PRESET_THING,
		kind: 'rule',
		name: 'Abschlag zuordnen',
		line: 9,
		target: 'create',
		status: 'new',
		settings: {},
		needs: [{ kind: 'contact', name: 'Stadtwerke' }],
		refused: { code: 'preset_unassigned', params: { kind: 'contact', name: 'Stadtwerke' } }
	};
	let presetDecisions = $state(
		new Decisions([
			{
				kind: 'contact',
				name: 'Stadtwerke',
				target: 'map',
				id: 's1',
				overwrite: false,
				enabled: true
			}
		])
	);
	let openDecisions = $state(new Decisions());
	let presetTarget = $state('s2');
	let importingPreset = $state(false);
	// The editors of a type and a field an import makes, filled in from the preset.
	let draftingType = $state(false);
	let draftingField = $state(false);
	let exportingPreset = $state(false);
	let editorTab = $state('one');
	let removing = $state(false);
	const SAMPLE_DOCUMENT: components['schemas']['DocumentDetails'] = {
		id: 'sample-document',
		title: m.dev_sample_document(),
		original_filename: 'sample.pdf',
		media_type: 'application/pdf',
		channel: 'web',
		sha256: '0'.repeat(64),
		uploaded_by: 'sample-user',
		space_id: 'sample-space',
		access: 'edit',
		contact_id: null,
		document_type_id: null,
		topic_id: null,
		tag_ids: [],
		document_date: '2026-07-31',
		fields: {},
		lane: 'yellow',
		confirmable: true,
		first_lane: 'yellow',
		page_count: 2,
		confirmed_at: null,
		space_confirmed_at: null,
		processing: { status: 'completed', run: 1, vision: false, nodes: [] },
		reviews: [],
		resubmission: null,
		retention: null,
		hidden: null,
		trash: null,
		created_at: '2026-08-01T08:00:00Z',
		updated_at: '2026-08-01T08:00:00Z'
	};
	let aliases = $state<string[]>(['Stadtwerke', 'SWM']);
	let folders = $state<string[]>(['INBOX']);
	const FOLDERS = ['INBOX', 'Archiv', 'Rechnungen'].map((value) => ({ value, label: value }));
	const DIALOGS = ['sm', 'md', 'lg', 'xl'] as const;
	const SAMPLE_SECRET = 'lekto_example_0000000000';
	const SAMPLE_CODE = '{\n  "title": "{{ title }}",\n  "day": "{{ document_date }}"\n}';
	const ALERTS = ['default', 'note', 'tip', 'warning', 'caution'] as const;
	/** The toggle chip, named by its prop. */
	const PRESSED = 'pressed';
	// A value that stands for documents, as the cases of the holders' evaluation show it.
	const VALUE = 'DE02 1203 0000 0000 2020 51';

	let pressed = $state(true);
	let checked = $state(true);
	let radio = $state('one');
	let on = $state(true);
	let picked = $state('one');
	let day = $state('2026-10-26');
	let step = $state(2);
	let moment = $state('2026-10-26T14:30');
	let view = $state('grid');
	let contact = $state('c1');
	let folded = $state(false);
	// A contact's row and a type's in a master data list, built alike (`columns`).
	const SAMPLE_ROWS: {
		name: string;
		icon: string | null;
		count: number;
		contact: boolean;
		field?: FieldType;
		groups: SampleTag[];
	}[] = [
		{ name: 'Stadtwerke Musterstadt', icon: null, count: 12, contact: true, groups: TAGS },
		{ name: 'Kontoauszug', icon: 'receipt', count: 48, contact: false, groups: TAGS.slice(1) },
		{ name: 'Garantieschein', icon: null, count: 3, contact: false, groups: [] },
		{ name: 'Rechnungsbetrag', icon: null, count: 31, contact: false, field: 'amount', groups: [] }
	];
	// What the signals propose for an open field: a value that exists, one the language model
	// read that does not exist yet.
	const source = (signal: Candidate['sources'][number]['signal'], names: boolean) => ({
		signal,
		names,
		score: null,
		threshold: null,
		similarity: null,
		votes: null,
		found: null,
		quote: null,
		documents: [],
		identifiers: [],
		named_in_text: false,
		recipient: false
	});
	const CANDIDATES: Candidate[] = [
		{
			value: 'c1',
			label: 'Muster Bank',
			contradicted: false,
			sources: [{ ...source('signal_neighbours', true), votes: 2, found: 3 }]
		},
		{
			value: null,
			label: 'Muster Verkehrsbetriebe',
			contradicted: false,
			sources: [source('signal_llm', false)]
		}
	];

	// A name proposed for a document by who may not create it: waiting, and rejected with a note.
	const PROPOSED: Proposal = {
		id: 'p1',
		kind: 'contact',
		name: 'Muster Verkehrsbetriebe',
		status: 'open',
		documents: [
			{
				document_id: 'd1',
				title: 'Rechnung Nr. 2026-0315',
				proposed_by: 'sample-sam',
				proposed_at: '2026-12-18T09:00:00Z'
			}
		],
		documents_hidden: 0,
		proposed_by: ['sample-sam'],
		created_at: '2026-12-18T09:00:00Z',
		proposed_at: '2026-12-18T09:00:00Z',
		decided_at: null,
		decided_by: null,
		note: '',
		made_id: null,
		exists: null
	};
	const REJECTED: Proposal = {
		...PROPOSED,
		id: 'p2',
		name: 'Beispiel Stadtwerke',
		status: 'rejected',
		decided_at: '2026-12-19T10:00:00Z',
		decided_by: 'sample-kim',
		note: 'Gibt es schon als Stadtwerke Beispiel GmbH.'
	};

	// The values of a filter's dialog: most first, the one without documents folded.
	const FILTER_VALUES = [
		{
			id: 'f1',
			label: 'Stadtwerke Musterstadt',
			count: 12,
			avatar: { contact: { name: 'Stadtwerke Musterstadt' } }
		},
		{
			id: 'f2',
			label: 'Muster Versicherung',
			count: 5,
			avatar: { contact: { name: 'Muster Versicherung' } }
		},
		{ id: 'f3', label: 'Kontoauszug', count: 3, avatar: { icon: 'receipt' } },
		{
			id: 'f4',
			label: 'Muster Bäckerei',
			count: 0,
			avatar: { contact: { name: 'Muster Bäckerei' } }
		}
	];
	let filterValues = $state<string[]>(['f2']);
	// Those left out of the values (three states: chosen, left out, neither).
	let filterLeft = $state<string[]>([]);
	function stepValue(id: string) {
		const next = stepped(
			{ ...NO_FILTERS, contacts: filterValues, [LEFT_OUT.contacts]: filterLeft },
			'contacts',
			id
		);
		filterValues = next.contacts ?? [];
		filterLeft = next.notContacts ?? [];
	}
	// What the search over every filter value finds: the sample tags, two contacts, a type.
	const SEARCH_LOOKUP = {
		contacts: [
			{ id: 's1', name: 'Stadtwerke Musterstadt', group_ids: [], logo: null },
			{ id: 's2', name: 'Muster Versicherung', group_ids: [], logo: null }
		],
		documentTypes: [{ id: 's3', name: 'Rechnung', icon: 'receipt', group_ids: [] }],
		tags: [],
		fields: [],
		spaces: [],
		users: []
	} as unknown as Lookup;
	const PRESET_LOOKUP: PresetLookup = {
		...SEARCH_LOOKUP,
		contacts: SEARCH_LOOKUP.contacts.map((contact) => ({ ...contact, aliases: [] })),
		lenses: []
	};
	let searchFilters = $state<Filters>(NO_FILTERS);
	// Chosen values as their chips: a contact, a type, a tag; a tag left out, the documents
	// without a topic, the status.
	let chosenFilters = $state<Filters>({
		...NO_FILTERS,
		contacts: ['s1'],
		types: ['s3'],
		tags: ['tag-0'],
		notTags: ['tag-1'],
		without: ['topic'],
		inbox: true
	});
	// The conditions of the filters, edited as a rule's; a lens among them.
	let conditionFilters = $state<Filters>(NO_FILTERS);
	const SAMPLE_LENSES = [{ id: 'sample-lens', name: 'Erledigt' }];
	// A role and who could have it: one member chosen here, one the identity provider gives.
	const SAMPLE_ROLE = {
		id: 'sample-role',
		name: 'Stammdaten',
		rights: ['manage:contacts', 'manage:document_types', 'manage:fields_create', 'manage:intake'],
		members: ['sample-sam', 'sample-jo'],
		created_at: '2026-12-01T09:00:00Z'
	} satisfies components['schemas']['RoleOut'];
	const SAMPLE_USERS: components['schemas']['UserOut'][] = [
		{ id: 'sample-sam', username: 'sam', role: 'user', active: true },
		{ id: 'sample-jo', username: 'jo', role: 'user', active: true, roles_from_provider: true },
		{ id: 'sample-kim', username: 'kim', role: 'user', active: true }
	];
	let editingRole = $state(false);
	const lensCondition = $state<FilterNode>({
		...newCondition('field'),
		field: 'lens',
		op: 'is_not',
		value: 'sample-lens'
	});
	let filterWords = $state('Muster');
	let filterDialog = $state(false);
	// The identifiers at contacts, grouped by contact (web/DESIGN.md, "Lists").
	const SAMPLE_CONTACTS = [
		{ id: 'c1', name: 'Stadtwerke Musterstadt', topic_ids: [] },
		{ id: 'c2', name: 'Muster Versicherung', topic_ids: [] }
	];
	let sampleNumbers = $state<IdentifierRow[]>([
		row('customer_number', '12345', 'manual', null, null, 'c1'),
		row('meter_number', '1ESY12345', 'learned', null, null, 'c1'),
		row('contract_number', 'MV-12345', 'learned', null, null, 'c2'),
		row('customer_number', 'MV12345', 'rejected', null, null, 'c2')
	]);
	let formOpen = $state(false);
	// "Feld setzen" on three documents, two of them invoices (web/DESIGN.md, "Choosing many").
	let settingField = $state(false);
	const SAMPLE_FIELDS = [
		{ id: 'f1', name: 'Rechnungsbetrag', data_type: 'amount', document_type_ids: ['s3'] },
		{ id: 'f2', name: 'Bezahlt', data_type: 'boolean', document_type_ids: null }
	].map((field) => ({ ...field, choices: [] })) as unknown as FieldDefinition[];
	const amount = (value: string) => ({ amount: value, currency: 'EUR' });
	const SAMPLE_VALUES = {
		since: new Date(Date.now() - 90 * DAY_MS).toISOString(),
		counts: { taken: 7, accepted: 1, corrected: 2, added: 1 },
		latest: [
			['d1', 'Kassenbon Baumarkt', 'taken', amount('38.50'), amount('38.50'), 'SUMME EUR 38,50'],
			[
				'd2',
				'Hotelrechnung August',
				'corrected',
				amount('227.90'),
				amount('237.90'),
				'Zwischensumme 227,90'
			],
			['d3', 'Beitragsrechnung 2027', 'added', null, amount('1204.80'), null]
		].map(([document_id, title, verdict, read, kept, quote]) => ({
			document_id,
			title,
			document_date: '2026-10-23',
			verdict,
			decided_at: '2026-12-01T10:00:00Z',
			read,
			kept,
			quote
		}))
	} as unknown as components['schemas']['FieldValuesOut'];
	let asking = $state(false);
	let via = $state<DecidedVia>('all');
	// The parts the pages build on, each for itself.
	let ruleOn = $state(true);
	let changing = $state(false);
	let cut = $state(true);
	let pageChosen = $state(false);
	let groupOpen = $state(true);
	let ordered = $state(['Haushalt', 'Steuer', 'Auto']);
	// More than five, so that the list scrolls its lenses (`Lenses`).
	const LENSES = [
		'Haushalt',
		'Steuer',
		'Versicherungen',
		'Auto',
		'Gesundheit',
		'Wohnung',
		'Arbeit',
		'Bank',
		'Verträge',
		'Kinder',
		'Urlaub',
		'Garten'
	].map((name, position) => ({
		id: `lens-${position}`,
		name,
		position
	})) as Lens[];
	const options = [
		{ value: 'one', label: `${m.dev_sample_option()} 1` },
		{ value: 'two', label: `${m.dev_sample_option()} 2` }
	];
	const CONTACTS = [
		{ value: 'c1', label: 'Stadtwerke Musterstadt' },
		{ value: 'c2', label: 'Muster Hausverwaltung', keywords: 'MHV' }
	];

	// The bar of the inbox, idle: nothing starts here.
	const nothing = () => {};
	const bulkRun = new BulkRun({
		onended: nothing,
		onchanged: nothing,
		names: () => ({ documents: [], lookup: null })
	});
</script>

<svelte:head><title>{m.dev_components_title()} · {m.app_name()}</title></svelte:head>

{#snippet chip(tag: SampleTag)}<TagChip {tag} look="group" size="sm" />{/snippet}

<div class="flex flex-col gap-6">
	<PageHeader title={m.dev_components_title()} subtitle={m.dev_components_hint()} />

	<section class="flex flex-col gap-3" aria-labelledby="dev-type">
		<SectionTitle id="dev-type">{m.dev_section_type()}</SectionTitle>
		<Eyebrow>{m.dev_sample_eyebrow()}</Eyebrow>
		<SectionTitle level={3}>{m.dev_sample_heading()}</SectionTitle>
		<SectionTitle level={3} size="card">{m.dev_sample_heading()}</SectionTitle>
		<GroupTitle count={formatNumber(12)}>{m.dev_sample_heading()}</GroupTitle>
		<GroupTitle tone="overdue">{m.dev_sample_heading()}</GroupTitle>
		<GroupTitle tone="review" count={formatNumber(3)}>{m.dev_sample_heading()}</GroupTitle>
		<GroupTitle tone="new" count={formatNumber(2)}>{m.dev_sample_heading()}</GroupTitle>
		<div class="flex items-end gap-6">
			<Logo />
		</div>
		<p class="max-w-prose">{m.dev_sample_text()}</p>
		<p class="text-sm text-muted-foreground">{m.dev_sample_text()}</p>
		<p class="text-meta text-muted-foreground">{m.dev_sample_text()}</p>
		<p class="text-xs text-muted-foreground">{m.dev_sample_text()}</p>
	</section>

	<section class="flex flex-col gap-3" aria-labelledby="dev-buttons">
		<SectionTitle id="dev-buttons">{m.dev_section_buttons()}</SectionTitle>
		<div class="flex flex-wrap items-center gap-3">
			{#each BUTTONS as variant (variant)}
				<Button {variant}>{variant}</Button>
			{/each}
		</div>
		<div class="flex flex-wrap items-center gap-3">
			<Button size="lg">{m.dev_sample_button()}</Button>
			<Button>
				<Plus aria-hidden="true" />
				{m.dev_sample_button()}
			</Button>
			<Button size="sm" variant="outline">{m.dev_sample_button()}</Button>
			<Button size="sm-phone-icon" variant="outline">
				<Pencil aria-hidden="true" />
				<span class="max-sm:sr-only">{m.dev_sample_button()}</span>
			</Button>
			<Button size="stack" variant="outline">
				<Pencil aria-hidden="true" />
				{m.dev_sample_button()}
			</Button>
			<Button size="inline" variant="link">{m.dev_sample_button()}</Button>
			<Button size="text" variant="link">{m.dev_sample_button()}</Button>
			<IconButton label={m.dev_sample_button()}><Pencil aria-hidden="true" /></IconButton>
			<IconButton label={m.dev_sample_button()} variant="outline">
				<Pencil aria-hidden="true" />
			</IconButton>
			<IconButton label={m.dev_sample_destructive()} size="sm" variant="destructive">
				<Trash2 aria-hidden="true" />
			</IconButton>
		</div>
	</section>

	<section class="flex flex-col gap-3" aria-labelledby="dev-badges">
		<SectionTitle id="dev-badges">{m.dev_section_badges()}</SectionTitle>
		{#each ['sm', 'md', 'lg'] as const as size (size)}
			<div class="flex flex-wrap items-center gap-2">
				{#each TONES as tone (tone)}
					<Badge variant={tone} {size}>{tone}</Badge>
				{/each}
				{#each ['outline', 'default'] as const as variant (variant)}
					<Badge {variant} {size}>{variant}</Badge>
				{/each}
			</div>
		{/each}
		<div class="flex flex-wrap items-center gap-2">
			<LaneBadge lane="green" />
			<LaneBadge lane="yellow" />
			<LaneBadge lane="red" />
			<LaneBadge lane={null} />
			<!-- A field Lekto computes from a template. -->
			<ComputedBadge />
		</div>
		<!-- A document's resubmission (due, then later), expired and hidden, and the menu of its
			row in the documents list. -->
		<div class="flex flex-wrap items-center gap-2">
			<DocumentStateMarks
				document={{
					resubmission: SAMPLE_RESUBMISSION,
					retention: { ...SAMPLE_RETENTION, until: '2026-01-31' },
					hidden: SAMPLE_HIDDEN
				}}
			/>
			<DocumentStateMarks
				document={{
					resubmission: { ...SAMPLE_RESUBMISSION, day: '2999-12-31' },
					retention: null,
					hidden: null
				}}
			/>
			<DocumentRowMenu
				document={{
					id: 'sample',
					title: m.dev_sample_text(),
					hidden: null,
					space_id: 'sample',
					resubmission: null
				}}
				href="#dev-badges"
				onchanged={() => {}}
			/>
		</div>
		<!-- A state in its tone: with its icon, or a plain fact without one. -->
		<div class="flex flex-wrap items-center gap-2">
			<StatusBadge tone="green" label={m.jobs_state_done()} />
			<StatusBadge tone="muted" label={m.jobs_state_due()} />
		</div>
		<!-- A recommendation goes without an icon. -->
		<div class="flex flex-wrap items-center gap-2">
			<Badge variant="green">{m.open_advise_confirm()}</Badge>
			<Badge variant="muted">{m.open_advise_reject()}</Badge>
		</div>
		<div class="flex flex-wrap items-center gap-4 text-xs text-muted-foreground">
			{#each [1, 2, 3] as const as level (level)}
				<span class="flex items-center gap-2">{level} <VolumeMeter {level} /></span>
			{/each}
			<Meter value={0.7} label={m.dev_sample_heading()} class="w-40" />
		</div>
	</section>

	<section class="flex flex-col gap-3" aria-labelledby="dev-chips">
		<SectionTitle id="dev-chips">{m.dev_section_chips()}</SectionTitle>
		{#each ['md', 'sm'] as const as size (size)}
			<div class="flex flex-wrap items-center gap-2">
				{#each CHIPS as variant (variant)}
					<Chip {variant} {size}>{variant}</Chip>
				{/each}
				<Chip {size} {pressed} onclick={() => (pressed = !pressed)}>{PRESSED}</Chip>
				<Chip
					{size}
					onremove={() => toast(m.dev_sample_remove())}
					removeLabel={m.dev_sample_remove()}
				>
					{#snippet icon()}<Tag class="size-3.5" aria-hidden="true" />{/snippet}
					{m.dev_sample_chip()}
				</Chip>
				<ChipRemove
					{size}
					label={m.dev_sample_remove()}
					onclick={() => toast(m.dev_sample_remove())}
				/>
				<Chip {size} href="#dev-chips" current>{m.dev_sample_chip()}</Chip>
				<Chip {size} href="#dev-chips">{m.dev_sample_chip()}</Chip>
			</div>
		{/each}
	</section>

	<section class="flex flex-col gap-3" aria-labelledby="dev-tag-chips">
		<SectionTitle id="dev-tag-chips" level={3} size="card">{m.dev_sample_chip()}</SectionTitle>
		<div class="flex flex-wrap items-center gap-2">
			<TagChip tag={TAGS[0]} />
			<TagChip tag={TAGS[1]} size="sm" />
			<TagChip tag={TAGS[2]} onremove={() => {}} removeLabel={m.dev_sample_remove()} />
			<TagChip
				tag={TAGS[2]}
				size="sm"
				look="topic"
				onremove={() => {}}
				removeLabel={m.dev_sample_remove()}
			/>
			<TagChip tag={TAGS[0]} change="added" />
			<TagChip tag={TAGS[1]} change="removed" />
		</div>
		<!-- One row that scrolls sideways where it does not fit. -->
		<div class="max-w-xs">
			<SidewaysRow label={m.dev_sample_chip()}>
				{#each [...TAGS, ...TAGS] as tag, index (index)}
					<TagChip {tag} />
				{/each}
			</SidewaysRow>
		</div>
		<div class="flex flex-wrap items-center gap-3">
			<EditButton label={m.dev_sample_button()} onclick={() => {}} />
			<InfoHint about={m.dev_sample_info()} text={m.dev_sample_info_text()} />
			<RuleSwitch
				name={m.dev_sample_heading()}
				enabled={ruleOn}
				onswitch={(next) => (ruleOn = next)}
			/>
		</div>
	</section>

	<!-- No tooltip of the browser: a text cut off in full, what is no control, one box for the
	     options of a picker (web/DESIGN.md, "Help and tooltips"). -->
	<section class="flex flex-col gap-3" aria-labelledby="dev-tooltips">
		<SectionTitle id="dev-tooltips">{m.dev_section_tooltips()}</SectionTitle>
		<CutText text={m.dev_sample_text()} class="block max-w-xs truncate" />
		<div class="flex flex-wrap items-center gap-3">
			<Tip text={m.dev_sample_info_text()}>
				{#snippet children(props)}
					<Badge {...props} variant="muted">{m.dev_sample_chip()}</Badge>
				{/snippet}
			</Tip>
			<TipGroup>
				<span class="flex gap-1">
					{@render option(Tag, m.dev_sample_tab_one())}
					{@render option(Upload, m.dev_sample_tab_two())}
					{@render option(InboxIcon, m.dev_sample_option())}
				</span>
			</TipGroup>
			<!-- A shortcut in a button's tooltip, and at the right of a menu item. -->
			<ShortcutTip shortcut={SHORTCUTS.dialogSubmit} label={m.save()}>
				{#snippet children(props)}<Button {...props}>{m.save()}</Button>{/snippet}
			</ShortcutTip>
			<span class="flex items-center gap-6 rounded-md border px-2 py-1.5 text-sm">
				{m.keys_upload()}
				<ShortcutKeys shortcut={SHORTCUTS.upload} />
			</span>
		</div>
		{#snippet option(Icon: typeof Tag, label: string)}
			<TipOption text={label}>
				{#snippet children(props)}
					<span
						{...props}
						role="img"
						aria-label={label}
						class="flex size-8 items-center justify-center rounded-md border"
					>
						<Icon class="size-4" aria-hidden="true" />
					</span>
				{/snippet}
			</TipOption>
		{/snippet}
	</section>

	<section class="flex flex-col gap-3" aria-labelledby="dev-beam">
		<SectionTitle id="dev-beam">{m.dev_section_beam()}</SectionTitle>
		<div class="flex max-w-md flex-col items-start gap-2">
			<BeamTitle title={m.dev_sample_document()} onview={() => toast(m.dev_sample_document())} />
			<BeamTitle title={VALUE} mono onview={() => toast(m.dev_sample_document())} />
		</div>
	</section>

	<section class="flex max-w-md flex-col gap-3" aria-labelledby="dev-stepper">
		<SectionTitle id="dev-stepper">{m.dev_section_stepper()}</SectionTitle>
		<Stepper
			side="start"
			label={m.dev_section_stepper()}
			text={m.beam_position({ current: step, total: 31 })}
			previous={step > 1 ? () => (step -= 1) : null}
			next={step < 31 ? () => (step += 1) : null}
			previousLabel={m.doc_previous()}
			nextLabel={m.doc_next()}
		/>
		<Stepper
			class="self-end"
			side="end"
			label={m.dev_section_stepper()}
			text={m.beam_position({ current: step, total: 31 })}
			previous={step > 1 ? () => (step -= 1) : null}
			next={step < 31 ? () => (step += 1) : null}
			previousLabel={m.doc_previous()}
			nextLabel={m.doc_next()}
		/>
	</section>

	<section class="flex max-w-sm flex-col gap-4" aria-labelledby="dev-fields">
		<SectionTitle id="dev-fields">{m.dev_section_fields()}</SectionTitle>
		<Field.Field>
			<span class="flex items-center gap-1.5">
				<Field.Label for="sample">{m.dev_sample_input()}</Field.Label>
				<InfoTip label={m.dev_sample_info()}>{m.dev_sample_info_text()}</InfoTip>
			</span>
			<Input id="sample" />
		</Field.Field>
		<Field.Field>
			<Field.Label for="sample-select">{m.dev_sample_option()}</Field.Label>
			<Select id="sample-select" {options} bind:value={picked} />
		</Field.Field>
		<Field.Field>
			<Field.Label for="sample-search">{m.dev_sample_search_select()}</Field.Label>
			<SearchSelect
				id="sample-search"
				title={m.dev_sample_search_select()}
				bind:value={contact}
				options={CONTACTS}
				placeholder={m.value_unset()}
				noneLabel={m.value_unset()}
			/>
		</Field.Field>
		<Field.Field>
			<Field.Label for="sample-date">{m.dev_sample_table_date()}</Field.Label>
			<DateInput id="sample-date" label={m.dev_sample_table_date()} bind:value={day} />
		</Field.Field>
		<Field.Field>
			<Field.Label for="sample-moment">{m.files_received_label()}</Field.Label>
			<DateInput
				id="sample-moment"
				label={m.files_received_label()}
				granularity="minute"
				bind:value={moment}
			/>
		</Field.Field>
		<Field.Field>
			<Field.Label for="sample-text">{m.dev_sample_input()}</Field.Label>
			<Textarea id="sample-text" />
		</Field.Field>
		<!-- The mailbox of a stored rule, which keeps it. -->
		<RuleChannelSelect
			id="sample-channel"
			label={m.mail_rule_mailbox()}
			hint={m.mail_rule_mailbox_hint()}
			value="m1"
			channels={[{ id: 'm1', name: 'Haushalt' }]}
			stored
		/>
		<!-- A field of a document that got another value while the person typed theirs. -->
		<FieldShell
			key="title"
			label={m.field_title()}
			inputId="sample-meanwhile"
			lookup={{ ...SEARCH_LOOKUP, tags: TAGS }}
			meanwhile={m.dev_sample_document()}
			onfocus={() => {}}
			onjump={() => {}}
		>
			<Input id="sample-meanwhile" value={m.dev_sample_text()} />
		</FieldShell>
		<SearchField bind:value={words} label={m.dev_sample_search_select()}>
			{#snippet end()}
				<KeyHint key="/" />
			{/snippet}
		</SearchField>
		<SearchField bind:value={words} label={m.dev_sample_search_select()} size="sm" />
		<Field.Field>
			<Field.Label id="sample-chips">{m.dev_sample_input()}</Field.Label>
			<ChipInput
				bind:values={aliases}
				labelledby="sample-chips"
				addLabel={m.dev_sample_button()}
				inputLabel={m.dev_sample_input()}
				maxlength={MASTER_LIMITS.alias}
				max={MASTER_LIMITS.aliases}
			/>
		</Field.Field>
		<MultiPicker
			label={m.dev_sample_option()}
			options={FOLDERS}
			selected={folders}
			onchange={(next) => (folders = next)}
		/>
		<Field.Field>
			<HintLabel label={m.dev_sample_input()} hint={m.dev_sample_info_text()} for="sample-hinted" />
			<Input id="sample-hinted" />
		</Field.Field>
		<Field.Field>
			<Field.Label for="sample-tags">{m.dev_section_chips()}</Field.Label>
			<TagPicker
				id="sample-tags"
				label={m.dev_section_chips()}
				title={m.dev_section_chips()}
				scope="document"
				tags={TAGS}
				selected={tagIds}
				onchange={(next) => (tagIds = next)}
			/>
		</Field.Field>
		<Field.Field>
			<Field.Label for="sample-period">{m.dev_sample_table_date()}</Field.Label>
			<PeriodInput
				id="sample-period"
				label={m.dev_sample_table_date()}
				value={period}
				onchange={(next) => (period = next)}
			/>
		</Field.Field>
		<ColorPicker id="sample-color" bind:value={color} />
		<IconPicker id="sample-icon" bind:value={icon} />
		<Choice bind:checked>{m.dev_sample_option()}</Choice>
		<div class="flex flex-col gap-2">
			<Choice type="radio" name="sample" value="one" bind:group={radio}>
				{m.dev_sample_option()} 1
			</Choice>
			<Choice type="radio" name="sample" value="two" bind:group={radio}>
				{m.dev_sample_option()} 2
			</Choice>
		</div>
		<div class="grid gap-2 sm:grid-cols-2">
			{#each ['one', 'two'] as value, index (value)}
				<ChoiceCard name="sample-card" {value} bind:group={radio}>
					<span class="text-sm font-medium">{m.dev_sample_option()} {index + 1}</span>
					<span class="text-sm text-muted-foreground">{m.dev_sample_dialog_text()}</span>
				</ChoiceCard>
			{/each}
		</div>
		<span class="flex items-center gap-2 text-sm">
			<Switch bind:checked={on} aria-label={m.dev_sample_option()} />
			{m.dev_sample_option()}
		</span>
		<SwitchRow
			bind:checked={on}
			label={m.dev_sample_option()}
			line={m.dev_sample_hint()}
			hint={m.dev_sample_info_text()}
			class="max-w-md"
		/>
		<!-- The date a retention period counts from, as a type, a type group or a tag has it. -->
		<div class="max-w-2xl">
			<DateTrigger bind:date={keepingPeriod} lookup={{ fields: [] }} purpose="retention" />
		</div>
	</section>

	<section class="flex flex-col gap-4" aria-labelledby="dev-tabs">
		<SectionTitle id="dev-tabs">{m.dev_section_tabs()}</SectionTitle>
		<TabBar
			label={m.dev_section_tabs()}
			current="one"
			tabs={[
				{ key: 'one', href: '#dev-tabs', label: m.dev_sample_tab_one(), count: 12 },
				{
					key: 'two',
					href: '#dev-tabs',
					label: m.dev_sample_tab_two(),
					marker: m.dev_sample_info()
				}
			]}
		/>
		<div class="flex flex-wrap items-center gap-3">
			<Segmented
				label={m.dev_section_tabs()}
				bind:value={view}
				options={[
					{ value: 'grid', label: m.dev_sample_tab_one(), icon: LayoutGrid },
					{ value: 'list', label: m.dev_sample_tab_two(), icon: List }
				]}
			/>
			<Segmented
				label={m.dev_section_tabs()}
				size="sm"
				names="hidden"
				bind:value={view}
				options={[
					{ value: 'grid', label: m.dev_sample_tab_one(), icon: LayoutGrid },
					{ value: 'list', label: m.dev_sample_tab_two(), icon: List }
				]}
			/>
			<!-- With counts, one option not to be chosen now. -->
			<Segmented
				label={m.dev_section_tabs()}
				bind:value={view}
				options={[
					{ value: 'grid', label: m.dev_sample_tab_one(), count: 12 },
					{ value: 'list', label: m.dev_sample_tab_two(), count: 3 },
					{ value: 'none', label: m.dev_sample_option(), disabled: true }
				]}
			/>
			<!-- The choice "Entschieden" of the page "System". -->
			<DecidedViaChoice bind:value={via} />
		</div>
	</section>

	<section class="flex flex-col gap-3" aria-labelledby="dev-cards">
		<SectionTitle id="dev-cards">{m.dev_section_cards()}</SectionTitle>
		<!-- The resubmission and the retention date of a document: for an editor, a reader, and
			a document that is not done yet. -->
		<div class="grid max-w-4xl gap-3 md:grid-cols-2">
			<KeepingCard
				document={SAMPLE_DOCUMENT}
				lookup={null}
				editable
				onchanged={() => {}}
				states={SAMPLE_KEEPING}
			/>
			<KeepingCard
				document={SAMPLE_DOCUMENT}
				lookup={null}
				editable={false}
				onchanged={() => {}}
				states={{ resubmission: null, retention: SAMPLE_KEEPING.retention }}
			/>
			<KeepingCard
				document={SAMPLE_DOCUMENT}
				lookup={null}
				editable
				onchanged={() => {}}
				states={SAMPLE_WAITING}
			/>
		</div>
		<div class="grid gap-3 sm:grid-cols-2">
			{#each CARDS as size (size)}
				<Card.Root {size} class="flex flex-col gap-1">
					<Card.Title level={3}>{size}</Card.Title>
					<p class="text-sm text-muted-foreground">{m.dev_sample_text()}</p>
				</Card.Root>
			{/each}
		</div>
		{#each ['open', 'nested', 'inset'] as const as tone (tone)}
			<Card.Root size="sm" {tone} class="flex max-w-xl flex-col gap-1">
				<Card.Title level={3}>{tone}</Card.Title>
				<p class="text-sm">{m.dev_sample_text()}</p>
			</Card.Root>
		{/each}
		<!-- The head brings the gap to the content below it. -->
		<Card.Root class="max-w-xl">
			<Card.Header>
				<Card.Title level={3}>{m.dev_sample_document()}</Card.Title>
				<Card.Description>{m.dev_sample_text()}</Card.Description>
				<Card.Action><Button variant="outline">{m.edit_do()}</Button></Card.Action>
			</Card.Header>
			<Card.Content>
				<p class="text-sm">{m.dev_sample_text()}</p>
			</Card.Content>
		</Card.Root>
		<!-- What a machine reads or writes; a secret is selected by one click. -->
		<div class="flex max-w-xl flex-col gap-3">
			<CodeBlock label={m.dev_section_cards()} class="max-h-24">{SAMPLE_CODE}</CodeBlock>
			<CodeBlock secret>{SAMPLE_SECRET}</CodeBlock>
			<SecretField label={m.dev_sample_input()} value={SAMPLE_SECRET} />
		</div>
		<Card.Root size="sm" class="flex max-w-xl flex-col gap-1">
			<p class="px-1 text-sm">{m.dev_sample_text()}</p>
			<FoldedGroup
				bind:open={folded}
				class="mt-1"
				count={m.dev_sample_folded_count()}
				hint={m.dev_sample_folded_hint()}
			>
				<p class="py-1 text-sm text-muted-foreground">{m.dev_sample_text()}</p>
				<p class="py-1 text-sm text-muted-foreground">{m.dev_sample_text()}</p>
			</FoldedGroup>
			<!-- The values of a chart. -->
			<ChartTable
				label={m.automation_months_label()}
				columns={[m.date_part_month(), m.lane_green(), m.lane_yellow(), m.lane_red()]}
				rows={[
					{ key: 9, name: monthLabel('2026-09-01', false), values: ['30', '10', '5'] },
					{ key: 10, name: monthLabel('2026-10-01', false), values: ['40', '14', '1'] }
				]}
			/>
		</Card.Root>
		{#snippet filterValuesSample()}
			<FilterValues
				items={FILTER_VALUES}
				selected={filterValues}
				excluded={filterLeft}
				onstep={stepValue}
				label={m.facet_contacts()}
				searchLabel={m.facet_search_contacts()}
				folded={{ count: () => m.facet_more_contacts_one(), hint: m.facet_folded_hint() }}
			/>
		{/snippet}
		<Card.Root size="sm" class="flex max-w-xs flex-col gap-3">
			<FilterSearch
				filters={searchFilters}
				values={valuesByKind(
					{ ...SEARCH_LOOKUP, tags: TAGS },
					null,
					false,
					searchFilters,
					undefined
				)}
				onchange={(next) => (searchFilters = next)}
				bind:query={filterWords}
			/>
		</Card.Root>
		<div class="flex flex-wrap gap-2">
			{#each filterChips(chosenFilters, { ...SEARCH_LOOKUP, tags: TAGS }) as chip (chip.key)}
				<ChosenFilterChip
					{chip}
					onremove={() =>
						dropChip(
							chip,
							() => chosenFilters,
							(next) => (chosenFilters = next)
						)}
				/>
			{/each}
		</div>
		<Card.Root size="sm" class="flex max-w-3xl flex-col gap-3">
			<ConditionRow
				bind:condition={() => asRule(lensCondition), (next) => Object.assign(lensCondition, next)}
				lookup={{ ...SEARCH_LOOKUP, tags: TAGS }}
				subjects={FILTER_CONDITION_FIELDS}
				lenses={SAMPLE_LENSES}
				onremove={() => {}}
			/>
			<FilterConditions
				filters={conditionFilters}
				lookup={{ ...SEARCH_LOOKUP, tags: TAGS }}
				lenses={SAMPLE_LENSES}
				onchange={(next) => (conditionFilters = next)}
			/>
		</Card.Root>
		<Card.Root size="sm" class="flex max-w-2xl flex-col gap-3">
			{@render filterValuesSample()}
			<Button variant="outline" class="w-fit" onclick={() => (filterDialog = true)}>
				{m.facet_contact()}
			</Button>
			<FilterDialog
				bind:open={filterDialog}
				title={m.facet_contact()}
				count={12}
				onclear={filterValues.length > 0 ? () => (filterValues = []) : undefined}
			>
				{@render filterValuesSample()}
			</FilterDialog>
		</Card.Root>
		<div class="grid max-w-3xl gap-3 sm:grid-cols-2">
			<!-- An admin is offered to make the new name; others read it as "neu". The value the
			     field holds is marked. -->
			<Card.Root size="sm" tone="open">
				<CandidateList
					candidates={CANDIDATES}
					current="c1"
					onpick={(value) => toast.info(String(value))}
					oncreate={(name) => toast.info(name)}
				/>
			</Card.Root>
			<Card.Root size="sm" tone="open">
				<CandidateList candidates={CANDIDATES} onpick={(value) => toast.info(String(value))} />
			</Card.Root>
			<!-- Who edits the document but may not create the name proposes it; then it waits, or
			     was rejected with a note. -->
			<Card.Root size="sm" tone="open">
				<CandidateList
					candidates={CANDIDATES}
					onpick={(value) => toast.info(String(value))}
					onpropose={(name) => toast.info(name)}
				/>
			</Card.Root>
			<Card.Root size="sm" tone="open" class="flex flex-col gap-3">
				<ProposalState proposal={PROPOSED} document="d1" users={SAMPLE_USERS} />
				<ProposalState proposal={REJECTED} document="d1" users={SAMPLE_USERS} />
			</Card.Root>
		</div>
		<Card.Root as="ul" size="flush" class="divide-y overflow-hidden">
			{#each SAMPLE_ROWS as sample (sample.name)}
				<MasterItemRow
					name={sample.name}
					about={m.dev_sample_hint()}
					facts={[{ text: m.dev_sample_text() }]}
					chips={sample.groups}
					{chip}
					rest={(groups) => groups.map((group) => group.name).join(', ')}
					noChips={sample.field && m.field_def_no_type()}
					chipsWidth="w-50"
					factsWidth="w-60"
					viewing={false}
					usage={{ count: sample.count, href: '#dev-cards' }}
					onopen={() => toast.info(sample.name)}
				>
					{#snippet lead()}
						{#if sample.contact}
							<ContactAvatar contact={sample} size="md" class="max-sm:size-10 max-sm:text-sm" />
						{:else if sample.field}
							<FieldTypeTile type={sample.field} class="max-sm:size-10 max-sm:[&_svg]:size-5" />
						{:else}
							<TypeAvatar icon={sample.icon} class="max-sm:size-10 max-sm:[&_svg]:size-5" />
						{/if}
					{/snippet}
				</MasterItemRow>
			{/each}
			<!-- A tag's row, with its chip and no column. -->
			<MasterRow
				onopen={() => toast.info(TAGS[0].name)}
				editLabel={m.master_edit({ name: TAGS[0].name })}
				usage={[{ count: 5, href: '#dev-cards' }]}
			>
				<TagChip tag={TAGS[0]} />
			</MasterRow>
		</Card.Root>
		<!-- The tile of each data type of a field, in its colour. -->
		<div class="flex flex-wrap gap-2">
			{#each FIELD_TYPES as type (type)}<FieldTypeTile {type} />{/each}
		</div>
		<!-- The tab "Werte" of a field's editor, with its bar of the verdicts. -->
		<Card.Root class="max-w-2xl p-5">
			<FieldValuesTab field={SAMPLE_FIELDS[0]} values={SAMPLE_VALUES} />
		</Card.Root>
		<VerdictBar verdicts={{ taken: 7, accepted: 1, corrected: 2, added: 1 }} class="h-3 max-w-md" />
		<div class="max-w-3xl">
			<IdentifiersEditor
				bind:rows={sampleNumbers}
				kinds={namingKinds()}
				contacts={SAMPLE_CONTACTS}
			/>
		</div>
	</section>

	<section class="flex flex-col gap-3" aria-labelledby="dev-rows">
		<SectionTitle id="dev-rows">{m.dev_section_rows()}</SectionTitle>
		<ul class="flex flex-col gap-2">
			<ListRow name={m.dev_sample_button()} onclick={() => {}}>
				{#snippet lead()}
					<Tag class="size-5 shrink-0 text-muted-foreground" aria-hidden="true" />
				{/snippet}
				{#snippet badges()}<Badge variant="note">{m.dev_sample_secondary()}</Badge>{/snippet}
				{#snippet lines()}
					<span class="text-sm text-muted-foreground">{m.dev_sample_dialog_text()}</span>
				{/snippet}
				{#snippet controls()}
					<Switch bind:checked={on} aria-label={m.dev_sample_option()} />
					<EditButton label={m.dev_sample_button()} onclick={() => {}} />
				{/snippet}
			</ListRow>
		</ul>
	</section>

	<section class="flex flex-col gap-3" aria-labelledby="dev-selection">
		<SectionTitle id="dev-selection">{m.dev_section_selection()}</SectionTitle>
		<SelectionBar count={m.selection_selected({ count: '3' })}>
			{#snippet lead()}
				<SelectionChooser>
					<DropdownMenu.Item>{m.dev_sample_secondary()}</DropdownMenu.Item>
				</SelectionChooser>
			{/snippet}
			{#snippet hint()}{m.dev_sample_dialog_text()}{/snippet}
			{#snippet actions()}
				<Button variant="outline" size="sm">
					<Tag aria-hidden="true" />{m.dev_sample_button()}
				</Button>
				<Button size="sm"><Pencil aria-hidden="true" />{m.dev_sample_button()}</Button>
			{/snippet}
		</SelectionBar>
		<InboxBulkBar
			tab={m.inbox_review()}
			count={12}
			all={false}
			total={137}
			run={bulkRun}
			start={async () => {}}
			onloaded={() => {}}
			onall={() => {}}
			onclear={() => {}}
			onend={() => {}}
		/>
	</section>

	<section class="flex flex-col gap-3" aria-labelledby="dev-tiles">
		<SectionTitle id="dev-tiles">{m.dev_section_tiles()}</SectionTitle>
		<div class="grid gap-4 sm:grid-cols-2">
			<Tile
				title={m.dev_sample_tile()}
				icon={InboxIcon}
				href="#dev-tiles"
				go={m.dev_sample_tile_go()}
			>
				<Figure count={12} label={m.overview_open()} />
				<ul class="flex flex-wrap gap-1.5">
					<li>
						<Badge variant="yellow">
							<TriangleAlert aria-hidden="true" />{m.overview_lane_yellow({ count: '12' })}
						</Badge>
					</li>
				</ul>
			</Tile>
		</div>
		<!-- The stat tile of the system page's tabs, in each tone. -->
		<div class="grid grid-cols-[repeat(auto-fit,minmax(150px,1fr))] gap-3">
			{#each ['plain', 'quiet', 'green', 'yellow', 'red'] as const as tone (tone)}
				<StatTile value={formatNumber(12)} label={tone} {tone} />
			{/each}
		</div>
	</section>

	<section class="flex flex-col gap-4" aria-labelledby="dev-states">
		<SectionTitle id="dev-states">{m.dev_section_states()}</SectionTitle>
		<SectionTitle size="card" tip={{ name: m.dev_section_states(), text: m.dev_sample_empty() }}>
			{m.dev_section_states()}
		</SectionTitle>
		<Loading />
		<LoadProblem problem={m.error_network()} onretry={() => toast.info(m.dev_sample_button())} />
		<!-- A failed reload, and a part of the app that did not arrive. -->
		<PanelState
			problem={m.dev_sample_text()}
			loading={false}
			onretry={() => toast.info(m.dev_sample_button())}
		>
			<DetailList class="max-w-md" rows={[[m.dev_sample_table_title(), m.dev_sample_document()]]} />
		</PanelState>
		<OnDemand wanted load={() => Promise.reject(new PartGone())} />
		<span class="flex items-center gap-2 text-sm">
			{m.dev_section_states()}
			<AlertDot label={m.error_network()} />
			<AlertDot tone="yellow" label={m.error_network()} />
		</span>
		<Pagination
			{page}
			total={240}
			{size}
			table="jobs"
			onchange={(next) => void (page = next)}
			onsize={(next) => (size = next)}
		/>
		<LoadMore list={growing} />
		<SortMenu
			options={SORTS}
			value={sort}
			short={{ key: m.dev_sample_table_date(), direction: 'down' }}
			onchange={(next) => (sort = next)}
		/>
		<DetailList
			class="max-w-md"
			rows={[
				[m.dev_sample_table_title(), m.dev_sample_document()],
				[m.dev_sample_table_date(), formatDate('2026-07-31')]
			]}
		/>
		<div class="max-w-md">
			<ChangePreview
				before={SAMPLE_DOCUMENT}
				preview={{
					document: { ...SAMPLE_DOCUMENT, title: m.dev_sample_text() },
					changed: ['title'],
					rules: [],
					visibility: null
				}}
				lookup={null}
			/>
		</div>
		<div class="max-w-2xl">
			<DocumentRow document={SAMPLE_DOCUMENT} lookup={null} href="#dev-states" />
		</div>
		<EmptyNote compact>
			{m.dev_sample_empty()}
			{#snippet action()}
				<Button variant="outline">
					<Plus aria-hidden="true" />
					{m.dev_sample_button()}
				</Button>
			{/snippet}
		</EmptyNote>
		<EmptyNote compact mascot>{m.inbox_empty()}</EmptyNote>
		<EmptyNote compact class="border-primary">
			{#snippet icon()}<Upload class="size-9 text-brand" aria-hidden="true" />{/snippet}
			<span class="block text-lg font-semibold text-foreground">{m.upload_drop_overlay()}</span>
			<span class="mt-1 block text-sm">{m.upload_drop_overlay_hint()}</span>
		</EmptyNote>
		<div class="flex max-w-xl flex-col gap-3">
			{#each ALERTS as variant (variant)}
				<Alert.Root {variant}>
					<Alert.Title>{variant}</Alert.Title>
					<Alert.Description>{m.error_network()}</Alert.Description>
				</Alert.Root>
			{/each}
		</div>
		<!-- The banners above a document: hidden (by a person, by a rule), in the trash, and held
			red for a file that came in again. -->
		<div class="flex max-w-xl flex-col gap-3">
			<HiddenBanner
				id="sample-document"
				title={m.dev_sample_document()}
				hidden={SAMPLE_HIDDEN}
				users={[]}
				editable
				onshown={() => {}}
			/>
			<HiddenBanner
				id="sample-document"
				title={m.dev_sample_document()}
				hidden={{ ...SAMPLE_HIDDEN, rule_id: '0199a6c4-0000-7000-8000-0000000000f1' }}
				users={[]}
				editable={false}
				onshown={() => {}}
			/>
			<TrashBanner
				document={SAMPLE_DOCUMENT}
				trash={SAMPLE_TRASH}
				users={[]}
				onrestored={() => {}}
				onpurged={() => {}}
			/>
			<TrashTwin
				documentId="sample-document"
				title={m.dev_sample_document()}
				twinId={null}
				users={[]}
				editable
			/>
			<div class="flex flex-col gap-2">
				<Skeleton class="h-4 w-3/4" />
				<Skeleton class="h-4 w-1/2" />
			</div>
		</div>
	</section>

	<section class="flex flex-col gap-3" aria-labelledby="dev-dialogs">
		<SectionTitle id="dev-dialogs">{m.dev_section_dialogs()}</SectionTitle>
		<div class="flex flex-wrap gap-3">
			<Button variant="outline" onclick={() => (confirming = true)}>
				<Trash2 aria-hidden="true" />
				{m.delete_title()}
			</Button>
			<Button variant="outline" onclick={() => (editing = true)}>
				{m.dev_sample_open_dialog()}
			</Button>
			<Button variant="outline" onclick={() => (changing = true)}>
				{m.dev_sample_alternative()}
			</Button>
			<ChangeDialog
				bind:open={changing}
				description={m.dev_sample_dialog_text()}
				submitLabel={m.dev_sample_button()}
				action={async () => {}}
			>
				<p>{m.dev_sample_text()}</p>
			</ChangeDialog>
			<EditorShell
				bind:open={editing}
				title={m.dev_sample_dialog_title()}
				tabs={[
					{ value: 'one', label: m.dev_sample_tab_one() },
					{ value: 'two', label: m.dev_sample_tab_two() }
				]}
				bind:tab={editorTab}
				action={async () => {}}
			>
				{#snippet headAction()}
					<PresetExportButton thing={{ kind: 'document_type', id: 's3', name: 'Rechnung' }} />
				{/snippet}
				<p class="text-sm">{m.dev_sample_dialog_text()}</p>
			</EditorShell>
			<Button variant="outline" onclick={() => (editingRole = true)}>
				{SAMPLE_ROLE.name}
			</Button>
			<RoleDialog
				bind:open={editingRole}
				role={SAMPLE_ROLE}
				users={SAMPLE_USERS}
				onsaved={() => {}}
				ondeleted={() => {}}
			/>
			<Button variant="outline" onclick={() => (removing = true)}>
				{m.dev_sample_destructive()}
			</Button>
			<FormDialog
				bind:open={removing}
				title={m.dev_sample_destructive()}
				submitLabel={m.dev_sample_destructive()}
				destructive
				action={async () => {}}
			>
				{#snippet children(error)}
					<p class="text-sm">{error ?? m.dev_sample_dialog_text()}</p>
				{/snippet}
			</FormDialog>
			<Button variant="outline" onclick={() => (sheet = true)}>{m.dev_sample_option()}</Button>
			<PhoneSheet bind:open={sheet} title={m.dev_sample_option()}>
				{#snippet close()}
					<Button variant="ghost" size="sm" onclick={() => (sheet = false)}>
						{m.dev_sample_toast()}
					</Button>
				{/snippet}
				<p class="p-4 text-sm">{m.dev_sample_text()}</p>
			</PhoneSheet>
			<Button variant="outline" onclick={() => (secret = SAMPLE_SECRET)}>
				{m.dev_sample_button()}
			</Button>
			<SecretDialog
				{secret}
				title={m.dev_section_dialogs()}
				description={m.dev_sample_dialog_text()}
				onclose={() => (secret = null)}
			/>
			<ConfirmDialog
				bind:open={confirming}
				title={m.delete_title()}
				description={m.dev_sample_empty()}
				confirmLabel={m.delete_title()}
				onconfirm={async () => {}}
			/>
			{#each DIALOGS as size (size)}
				<Dialog.Root>
					<Dialog.Trigger>
						{#snippet child({ props })}
							<Button variant="outline" {...props}>{m.dev_sample_open_dialog()} · {size}</Button>
						{/snippet}
					</Dialog.Trigger>
					<Dialog.Content {size}>
						<Dialog.Header>
							<Dialog.Title>{m.dev_sample_dialog_title()}</Dialog.Title>
							<Dialog.Description>{m.dev_sample_dialog_text()}</Dialog.Description>
						</Dialog.Header>
					</Dialog.Content>
				</Dialog.Root>
			{/each}
			<Button variant="outline" onclick={() => (formOpen = true)}>
				{m.dev_sample_open_form()}
			</Button>
			<Button variant="outline" onclick={() => (settingField = true)}>
				{m.bulk_field_title()}
			</Button>
			<BulkFieldDialog
				bind:open={settingField}
				fields={SAMPLE_FIELDS}
				types={[
					{ type: 's3', count: 2 },
					{ type: null, count: 1 }
				]}
				documents={bulkDocuments(3)}
				start={async () => {}}
			/>
			{#each ['one', 'many', 'none'] as const as kind (kind)}
				<Button variant="outline" onclick={() => (resubmitting = kind)}>
					{m.document_resubmit()} · {kind}
				</Button>
			{/each}
			<ResubmitDialog
				bind:open={() => resubmitting !== null, (value) => !value && (resubmitting = null)}
				title={m.document_resubmit()}
				submitLabel={m.document_resubmit()}
				many={resubmitting === 'many' ? 3 : null}
				rules={resubmitting === 'one' ? [{ id: 'sample-rule', name: m.dev_sample_document() }] : []}
				ruleHref="#dev-dialogs"
				action={async () => {}}
			/>
			<Button variant="outline" onclick={() => (asking = true)}>{m.password_current()}</Button>
			<PasswordDialog
				bind:open={asking}
				title={m.dev_sample_dialog_title()}
				description={m.dev_sample_dialog_text()}
				submitLabel={m.dev_sample_button()}
				onsubmit={async () => {}}
			/>
			<Button variant="outline" onclick={() => toast.success(m.dev_sample_toast())}>
				{m.dev_sample_show_toast()}
			</Button>
		</div>
		<FormDialog
			bind:open={formOpen}
			title={m.dev_sample_dialog_title()}
			description={m.dev_sample_dialog_text()}
			submitLabel={m.dev_sample_button()}
			action={async () => {}}
			alternative={{ label: m.dev_sample_alternative(), action: async () => {} }}
		>
			<Field.Field>
				<Field.Label for="sample-form">{m.dev_sample_input()}</Field.Label>
				<Input id="sample-form" />
			</Field.Field>
		</FormDialog>
	</section>

	<section class="flex flex-col gap-3" aria-labelledby="dev-presets">
		<SectionTitle id="dev-presets">{m.dev_section_presets()}</SectionTitle>
		<div class="flex flex-wrap gap-3">
			<Button variant="outline" onclick={() => (importingPreset = true)}>
				{m.preset_import()}
			</Button>
			<PresetImportDialog bind:open={importingPreset} title={m.preset_import_title()} />
			<PresetNewMenu
				label={m.webhook_new()}
				href="#dev-presets"
				kind="webhook"
				title={m.preset_import_webhooks()}
			/>
			<Button variant="outline" onclick={() => (exportingPreset = true)}>
				{m.preset_export()}
			</Button>
			<PresetExportDialog
				bind:open={exportingPreset}
				thing={{ kind: 'tag', id: 'tag-0', name: 'Haushalt' }}
			/>
			<Button variant="outline" onclick={() => (draftingType = true)}>
				{m.preset_edit()} · {m.thing_document_type()}
			</Button>
			<MasterDataDialog
				bind:open={draftingType}
				title={m.master_add_type()}
				kind="document-types"
				draft={{
					id: '',
					name: 'Rechnung',
					created_at: '',
					document_count: null,
					description: 'Eine Rechnung mit Betrag und Fälligkeit.',
					group_ids: [],
					retention: null
				}}
				tags={TAGS}
				fields={SAMPLE_FIELDS}
				submitLabel={m.preset_draft_take()}
				onsubmit={async () => {}}
			/>
			<Button variant="outline" onclick={() => (draftingField = true)}>
				{m.preset_edit()} · {m.thing_field()}
			</Button>
			<FieldDialog
				bind:open={draftingField}
				types={[]}
				draft={{ field: SAMPLE_FIELDS[0], ontake: () => {} }}
				onsaved={() => {}}
			/>
		</div>
		<div class="grid max-w-3xl gap-6">
			<PresetCatalog entries={PRESET_ENTRIES} bind:chosen={presetChosen} />
			<PresetPaste bind:yaml={presetYaml} />
			<PresetPreview
				preview={PRESET_PREVIEW}
				decisions={presetDecisions}
				lookup={PRESET_LOOKUP}
				ondecide={(decision) => (presetDecisions = presetDecisions.with(decision))}
			/>
			<!-- States the preview above does not show: refused, and a reference still open. -->
			<Card.Root as="ul" size="flush" class="flex flex-col divide-y overflow-hidden">
				<PresetThingRow
					thing={PRESET_REFUSED}
					preview={PRESET_PREVIEW}
					decisions={openDecisions}
					lookup={PRESET_LOOKUP}
					ondecide={(decision) => (openDecisions = openDecisions.with(decision))}
				/>
				<PresetReferenceRow
					reference={{ ...PRESET_PREVIEW.references[0], target: null, id: null }}
					preview={PRESET_PREVIEW}
					decisions={openDecisions}
					lookup={PRESET_LOOKUP}
					ondecide={(decision) => (openDecisions = openDecisions.with(decision))}
				/>
			</Card.Root>
			<div class="max-w-sm">
				<PresetTargetPicker
					kind="contact"
					lookup={PRESET_LOOKUP}
					value={presetTarget}
					label={m.preset_pick({ kind: m.thing_contact() })}
					onchange={(id) => (presetTarget = id)}
				/>
			</div>
		</div>
	</section>

	<section class="flex flex-col gap-3" aria-labelledby="dev-data">
		<SectionTitle id="dev-data">{m.dev_section_data()}</SectionTitle>
		<div class="flex flex-col gap-2 text-sm text-muted-foreground">
			<span>{formatDate(new Date())}</span>
			<span>{formatNumber(1234567.891)}</span>
			<span>{formatMoney('1234.50', 'EUR')}</span>
		</div>
		<Progress value={40} class="max-w-sm" aria-label={m.dev_sample_heading()} />
		<div class="max-w-xs">
			<Lenses
				lenses={LENSES}
				active="lens-0"
				href={() => '#dev-data'}
				allHref="#dev-data"
				trashHref="#dev-data"
				counts={{ all: 48, trash: 2, 'lens-0': 12, 'lens-1': 3 }}
				onadd={() => {}}
				onorder={() => {}}
			/>
		</div>
		<Lenses
			variant="chips"
			lenses={LENSES.slice(0, 2)}
			active={null}
			href={() => '#dev-data'}
			allHref="#dev-data"
			trashHref="#dev-data"
			counts={{ trash: 2 }}
			onadd={() => {}}
			onorder={() => {}}
		/>
		<!-- A list to put in order (the lenses, a lens's card fields). -->
		<span id="dev-order" class="sr-only">{m.lens_title()}</span>
		<OrderList
			bind:items={ordered}
			key={(name) => name}
			name={(name) => name}
			labelledby="dev-order"
			class="max-w-sm"
		/>
		<!-- A page of a stack with the gap after it (the page editor). -->
		<div class="flex items-stretch">
			<PageTile
				image="{BASE}/icon-192.png"
				label={m.dev_sample_document()}
				chosen={pageChosen}
				tabindex={0}
				onchoose={() => (pageChosen = !pageChosen)}
			/>
			<PageCut after={1} {cut} ontoggle={() => (cut = !cut)} />
		</div>
		<DryRunGroup count={formatNumber(2)} open={groupOpen} onfold={() => (groupOpen = !groupOpen)}>
			{#snippet head()}{m.dev_sample_text()}{/snippet}
			{#each rows.slice(0, 2) as row (row.title)}
				<li class="px-4 py-3">{row.title}</li>
			{/each}
		</DryRunGroup>
		<!-- Comes once more than a screen lies above. -->
		<ToTop current={1} total={3} />
		<Card.Root size="flush">
			<Table.Root label={m.dev_section_data()}>
				<Table.Header>
					<Table.Row>
						<Table.Head>{m.dev_sample_table_title()}</Table.Head>
						<Table.Head>{m.dev_sample_table_date()}</Table.Head>
						<Table.Head>{m.dev_sample_table_lane()}</Table.Head>
					</Table.Row>
				</Table.Header>
				<Table.Body>
					{#each rows as row (row.title)}
						<Table.Row>
							<Table.Cell class="font-medium">{row.title}</Table.Cell>
							<Table.Cell class="text-muted-foreground tabular-nums">
								{formatDate(row.date)}
							</Table.Cell>
							<Table.Cell><LaneBadge lane={row.lane} /></Table.Cell>
						</Table.Row>
					{/each}
				</Table.Body>
			</Table.Root>
		</Card.Root>
	</section>
</div>
