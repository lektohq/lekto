<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-document.md`.
	import AlarmClock from '@lucide/svelte/icons/alarm-clock';
	import Eye from '@lucide/svelte/icons/eye';
	import EyeOff from '@lucide/svelte/icons/eye-off';
	import Waypoints from '@lucide/svelte/icons/waypoints';
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import Download from '@lucide/svelte/icons/download';
	import Ellipsis from '@lucide/svelte/icons/ellipsis';
	import FilePenLine from '@lucide/svelte/icons/file-pen-line';
	import FileUp from '@lucide/svelte/icons/file-up';
	import FolderInput from '@lucide/svelte/icons/folder-input';
	import RefreshCw from '@lucide/svelte/icons/refresh-cw';
	import RotateCcw from '@lucide/svelte/icons/rotate-ccw';
	import ScanText from '@lucide/svelte/icons/scan-text';
	import Trash2 from '@lucide/svelte/icons/trash-2';
	import { mergeProps } from 'bits-ui';
	import type { Snippet } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { page } from '$app/state';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import { BASE } from '#lib/base.ts';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import { moveTargets, retryProcessing } from '#lib/components/document/actions.ts';
	import LaneBadge from '#lib/components/LaneBadge.svelte';
	import ReprocessFields from '#lib/components/ReprocessFields.svelte';
	import ShortcutKeys from '#lib/components/ShortcutKeys.svelte';
	import Select from '#lib/components/Select.svelte';
	import ProcessingProgress from '#lib/components/ProcessingProgress.svelte';
	import { Button, buttonVariants } from '#lib/components/ui/button/index.ts';
	import * as DropdownMenu from '#lib/components/ui/dropdown-menu/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import * as Tooltip from '#lib/components/ui/tooltip/index.ts';
	import { documentApi, tabHref, type Neighbours } from '#lib/document-view.ts';
	import { reportError } from '#lib/errors.ts';
	import { isShortcut } from '#lib/key-shortcut.ts';
	import { hinted, keyshortcuts } from '#lib/shortcut-hints.svelte.ts';
	import { SHORTCUTS, type Shortcut } from '#lib/shortcuts.ts';
	import { readersLaterText, visibleText, type Viewer } from '#lib/filing.ts';
	import { formatDate, formatNumber, quoted } from '#lib/i18n.ts';
	import { spaceLabel, userLabel, userName, type Lookup } from '#lib/masterdata.svelte.ts';
	import { NODE_LABELS } from '#lib/node-labels.ts';
	import { canChange, canEditPages, canReplaceFile } from '#lib/permissions.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { isReprocessNode, progress, reprocessable, type GraphNode } from '#lib/pipeline.ts';
	import { phone } from '#lib/phone.svelte.ts';
	import { session } from '#lib/session.svelte.ts';
	import { cn } from '#lib/utils.ts';
	import {
		adviceText,
		readBySetting,
		visionAvailable,
		type Reading,
		type Vision
	} from '#lib/vision.ts';
	import { Choice } from '#lib/components/ui/choice/index.ts';
	import DocumentBackLink from '#lib/components/document/DocumentBackLink.svelte';
	import IconButton from '#lib/components/IconButton.svelte';
	import DocumentPlace from '#lib/components/document/DocumentPlace.svelte';
	import PageTitle from '#lib/components/page/PageTitle.svelte';
	import { leaveDocument } from '#lib/way-back.ts';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import TrashBanner from '#lib/components/document/TrashBanner.svelte';
	import HiddenBanner from '#lib/components/document/HiddenBanner.svelte';
	import ResubmitDialog from '#lib/components/document/ResubmitDialog.svelte';
	import { resubmissionRuleHref, weekdayDate } from '#lib/resubmission.ts';
	import { heldForTrash, trashedToast, undoTrash } from '#lib/trash.ts';
	import FormDialog from '#lib/components/FormDialog.svelte';
	import PageEditor from '#lib/components/document/PageEditorOnDemand.svelte';
	import VersionUpload from '#lib/components/document/VersionUpload.svelte';

	type Document = components['schemas']['DocumentDetails'];
	type ReprocessNode = components['schemas']['ReprocessNode'];
	type RuleRef = components['schemas']['RuleRef'];

	// The head of the document view: the way back (to the inbox or to the document list, with
	// the place among the documents there), title, lane and file, and what one can do with it.
	// Contact, type, topic and tags are in the form beside the pages, not here.
	let {
		document,
		lookup,
		graph,
		archive,
		inbox,
		list = null,
		vision = null,
		reading = null,
		onchanged,
		onleave,
		onmerged
	}: {
		document: Document;
		lookup: Lookup | null;
		graph: readonly GraphNode[];
		/** The archive PDF exists. */
		archive: boolean;
		/** Opened from the inbox: the documents before and after this one. */
		inbox: Neighbours | null;
		/** Opened from the document list: the documents before and after this one. */
		list?: Neighbours | null;
		/** The vision language model documents can be read with, if one is configured. */
		vision?: Vision | null;
		/** How the document's text was read, and whether the model is advised. */
		reading?: Reading | null;
		/** After an action that changed the document. */
		onchanged: () => void;
		/** The document leaves the person's hands (deleted, handed over), just before the view
		 * goes back. */
		onleave?: () => void;
		/** The document was merged into `target`, which takes its place. */
		onmerged?: (target: string) => void;
	} = $props();

	let moveOpen = $state(false);
	let reprocessOpen = $state(false);
	let visionOpen = $state(false);
	// Reprocessing from OCR a document the vision model read: read with it again (asked).
	let visionAgain = $state(true);
	let target = $state('');
	let fromNode = $state<ReprocessNode>('ocr');
	let busy = $state(false);
	let editing = $state(false);
	let downloading = $state(false);
	let upload = $state<ReturnType<typeof VersionUpload> | null>(null);
	let resubmitting = $state(false);
	// The rules that react to the document's resubmission, asked when the dialog opens.
	let resubmissionRules = $state<RuleRef[] | null>(null);

	const base = $derived(documentApi(document.id));
	const user = $derived(session.user);
	// Editors of the document's space (and admins) change, move and delete it; in the trash it
	// is read only, with the banner that restores it.
	const manageable = $derived(canChange(document, user));
	const status = $derived(document.processing.status);
	const users = $derived(lookup?.users ?? []);
	// Into a space the caller edits, or handed over into another user's personal space (the
	// filing box of the form offers the same move).
	const targets = $derived(moveTargets(lookup, user, document.space_id));
	const space = $derived(lookup?.spaces.find((space) => space.id === document.space_id) ?? null);
	// Who sees the document besides the caller: the editors of its space, its readers once it
	// is green (as the filing box says it).
	const viewer: Viewer = $derived({ id: user?.id, admin: session.isAdmin });
	const green = $derived(document.lane === 'green');
	const visibleTo = $derived(space ? visibleText(space.members, viewer, green) : null);
	const readersLater = $derived(space ? readersLaterText(space.members, viewer, green) : null);
	const uploader = $derived(
		document.uploaded_by && document.uploaded_by !== user?.id
			? userName(users, document.uploaded_by)
			: null
	);
	const running = $derived(progress(document.processing));
	// Nodes a reprocessing may start from: the graph decides (never past a failed node).
	const nodes = $derived(
		reprocessable(graph, document.processing)
			.filter(isReprocessNode)
			.map((node) => ({ value: node, label: NODE_LABELS[node]() }))
	);
	// Sending the pages to the vision model is the person's decision, here or from the advice.
	const readable = $derived(manageable && visionAvailable(vision, graph, document.processing));
	const advice = $derived(adviceText(reading));
	// From the text recognition on, the model reads by itself as set (`LEKTO_VISION_READ`); else
	// a text it read last time is lost.
	const bySetting = $derived(fromNode === 'ocr' ? readBySetting(vision) : null);
	const lost = $derived(bySetting ?? m.reprocess_vision_lost());
	// The text recognition runs again on a document the model read last time: ask whether the
	// model reads every page again, chosen by default, where it can. Not where it read by
	// itself and still does: the run follows the setting.
	const askVision = $derived(
		fromNode === 'ocr' &&
			(reading?.vision ?? false) &&
			((reading?.asked ?? false) || bySetting === null)
	);
	const withVision = $derived(askVision && readable && visionAgain);
	const visionRunning = $derived(document.processing.vision && running.running.includes('ocr'));
	// A file of pages, not a mail, while it is not processed: its file is replaced (a new
	// version), its pages are edited where they are there.
	const replaceable = $derived(canReplaceFile(document, user));
	const pagesEditable = $derived(canEditPages(document, user));

	async function edited(result: components['schemas']['EditedDocuments'], target: string | null) {
		toast.success(result.merged.length > 0 ? m.merge_done() : m.page_edit_done());
		if (target === null) {
			onleave?.();
			await leaveDocument(Boolean(inbox));
		} else if (target !== document.id) {
			// Merged into another document: this one is gone, that one takes its place.
			onmerged?.(target);
		} else {
			onchanged();
		}
	}

	/** Ask whether the vision model shall read the document (also from the advice). */
	export function startVision() {
		if (readable) visionOpen = true;
	}

	/** Open the move dialog (also from the filing box of the form). */
	export function startMove() {
		if (!manageable || targets.length === 0) return;
		target = targets[0].value;
		moveOpen = true;
	}

	// What the menus offer, and their keys (`lib/shortcuts.ts`): R, P and # as in "…", D opens the
	// download's menu.
	const canReprocess = $derived(manageable && status !== 'processing' && nodes.length > 0);

	function keydown(event: KeyboardEvent) {
		const key = (shortcut: Shortcut) => isShortcut(event, shortcut);
		let act: (() => void) | null = null;
		if (key(SHORTCUTS.documentDownload)) act = () => (downloading = true);
		else if (key(SHORTCUTS.documentReprocess) && canReprocess && !busy) act = startReprocess;
		else if (key(SHORTCUTS.documentPages) && pagesEditable && !busy) act = () => (editing = true);
		else if (key(SHORTCUTS.documentDelete) && manageable && !busy) act = remove;
		if (!act) return;
		event.preventDefault();
		act();
	}

	/** Open the reprocessing dialog (also from the log). */
	export function startReprocess() {
		if (nodes.length === 0) return;
		fromNode = nodes[0].value;
		visionAgain = true;
		reprocessOpen = true;
	}

	function download(url: string) {
		const link = window.document.createElement('a');
		link.href = url;
		link.download = '';
		link.click();
	}

	async function act(action: () => Promise<unknown>, done: string): Promise<boolean> {
		busy = true;
		try {
			await action();
			toast.success(done);
			onchanged();
			return true;
		} catch (error) {
			reportError(error);
			return false;
		} finally {
			busy = false;
		}
	}

	async function retry() {
		await act(() => retryProcessing(document.id), m.retry_started());
	}

	// Run by the dialog's form (`FormDialog`): it is busy meanwhile, closes when this resolves
	// and shows the error when it throws.
	async function reprocess() {
		const params = { params: { path: { id: document.id } } };
		await (withVision
			? unwrap(api.POST('/api/v1/documents/{id}/vision', params))
			: unwrap(
					api.POST('/api/v1/documents/{id}/reprocess', {
						...params,
						body: { from_node: fromNode }
					})
				));
		toast.success(withVision ? m.vision_started() : m.reprocess_started());
		onchanged();
	}

	async function readWithVision() {
		await unwrap(
			api.POST('/api/v1/documents/{id}/vision', { params: { path: { id: document.id } } })
		);
		toast.success(m.vision_started());
		onchanged();
	}

	async function move() {
		if (!target) return;
		const into = lookup?.spaces.find((space) => space.id === target);
		const receiver = users.find(
			(other) => other.personal_space_id === target && other.id !== user?.id
		);
		await unwrap(
			api.POST('/api/v1/documents/{id}/move', {
				params: { path: { id: document.id } },
				body: { space_id: target }
			})
		);
		// Handed over (a personal space the caller is no member of is not among their spaces),
		// or into a space the caller only reads: the document leaves their hands, and the view
		// goes back where it came from instead of showing it gone.
		if (!into || into.role !== 'edit') {
			toast.success(receiver ? m.move_handed_over({ name: userLabel(receiver) }) : m.move_done());
			moveOpen = false;
			onleave?.();
			await leaveDocument(Boolean(inbox));
			return;
		}
		toast.success(m.move_done());
		onchanged();
	}

	// Into the trash without asking: the toast takes it back ("Rückgängig").
	async function remove() {
		const { id, title } = document;
		busy = true;
		try {
			await unwrap(api.DELETE('/api/v1/documents/{id}', { params: { path: { id } } }));
		} catch (error) {
			reportError(error);
			return;
		} finally {
			busy = false;
		}
		trashedToast({ title, undo: () => undoTrash(id, title) });
		await leave();
	}

	async function leave() {
		onleave?.();
		await leaveDocument(Boolean(inbox));
	}

	async function startResubmit() {
		resubmissionRules = null;
		resubmitting = true;
		try {
			const found = await unwrap(
				api.GET('/api/v1/documents/{id}/resubmission', { params: { path: { id: document.id } } })
			);
			resubmissionRules = found.rules;
		} catch {
			resubmissionRules = null;
		}
	}

	async function resubmit(day: string, note: string) {
		await unwrap(
			api.PUT('/api/v1/documents/{id}/resubmission', {
				params: { path: { id: document.id } },
				body: { day, note }
			})
		);
		toast.success(m.resubmitted_one({ title: quoted(document.title), day: weekdayDate(day) }));
		onchanged();
	}

	// Out of lists, the search and the counts, at once; the banner shows it again.
	async function hide() {
		busy = true;
		try {
			await unwrap(
				api.PUT('/api/v1/documents/{id}/hidden', { params: { path: { id: document.id } } })
			);
			toast.success(m.hidden_one({ title: quoted(document.title) }));
			onchanged();
		} catch (error) {
			reportError(error);
		} finally {
			busy = false;
		}
	}

	async function unhide() {
		busy = true;
		try {
			await unwrap(
				api.DELETE('/api/v1/documents/{id}/hidden', { params: { path: { id: document.id } } })
			);
			toast.success(m.unhidden_one({ title: quoted(document.title) }));
			onchanged();
		} catch (error) {
			reportError(error);
		} finally {
			busy = false;
		}
	}
</script>

<svelte:window onkeydown={keydown} />

<div class="flex flex-col gap-3.5">
	<div class="flex min-h-9 items-center gap-3">
		<DocumentBackLink inbox={Boolean(inbox)} />
		<DocumentPlace {inbox} {list} />
	</div>

	<header class="flex flex-wrap items-start justify-between gap-4">
		<div class="flex min-w-0 flex-col gap-1.5">
			<div class="flex flex-wrap items-center gap-3">
				<PageTitle>{document.title}</PageTitle>
				{#if document.trash}
					<Badge variant="muted" size="lg">
						<Trash2 aria-hidden="true" strokeWidth={2.2} />
						{m.trash_badge()}
					</Badge>
				{:else}
					<LaneBadge lane={document.lane} />
				{/if}
			</div>
			<p class="text-sm text-muted-foreground">
				{document.original_filename} · {m.doc_received({ date: formatDate(document.created_at) })}
				{#if space}
					· {spaceLabel(space, users, user?.id)} ·
					{visibleTo}
					{#if readersLater}· {readersLater}{/if}
				{/if}
				{#if uploader}· {m.uploaded_by({ name: uploader })}{/if}
				{#if document.page_count}· {m.doc_pages({ count: formatNumber(document.page_count) })}{/if}
			</p>
			{#if status === 'processing'}
				{#if visionRunning}
					<p class="text-sm text-muted-foreground" role="status">
						{m.doc_processing_vision({
							done: formatNumber(running.done),
							total: formatNumber(running.total)
						})}
					</p>
				{/if}
				<ProcessingProgress
					processing={document.processing}
					href={tabHref(page.url, 'processing')}
					compact={visionRunning}
					class="max-w-md"
				/>
			{/if}
		</div>
		<!-- On a phone the actions are icons in one row; their names are read out and shown as a
		     tooltip there (`named`). One with a single icon is a square of 44 px there. -->
		<div class="flex flex-wrap gap-2">
			{#if document.contact_id}
				<!-- The stream of its contact. -->
				{#snippet stream(props: Record<string, unknown>)}
					<a
						{...props}
						href="{BASE}/documents?contact={document.contact_id}&layout=stream"
						class={cn(buttonVariants({ variant: 'outline' }), 'max-sm:w-11 max-sm:px-0')}
					>
						<Waypoints aria-hidden="true" />
						<span class="max-sm:sr-only">{m.doc_show_stream()}</span>
					</a>
				{/snippet}
				{@render named(m.doc_show_stream(), stream)}
			{/if}
			<DropdownMenu.Root bind:open={downloading}>
				<DropdownMenu.Trigger>
					{#snippet child({ props: menu })}
						{#snippet trigger(props: Record<string, unknown>)}
							<button
								{...mergeProps(menu, props)}
								class={cn(buttonVariants({ variant: 'outline' }), 'max-sm:px-3')}
							>
								<Download aria-hidden="true" />
								<span class="max-sm:sr-only">{m.doc_download()}</span>
								<ChevronDown aria-hidden="true" />
							</button>
						{/snippet}
						{@render named(m.doc_download(), trigger, SHORTCUTS.documentDownload)}
					{/snippet}
				</DropdownMenu.Trigger>
				<DropdownMenu.Content align="end">
					<DropdownMenu.Item onSelect={() => download(`${base}/original`)}>
						{m.download_original()}
					</DropdownMenu.Item>
					{#if archive}
						<DropdownMenu.Item onSelect={() => download(`${base}/archive`)}>
							{m.download_archive()}
						</DropdownMenu.Item>
					{/if}
				</DropdownMenu.Content>
			</DropdownMenu.Root>
			{#if manageable}
				{#snippet move(props: Record<string, unknown>)}
					<Button
						{...mergeProps(props, { onclick: startMove })}
						variant="outline"
						class="max-sm:w-11 max-sm:px-0"
						disabled={targets.length === 0}
					>
						<FolderInput aria-hidden="true" />
						<span class="max-sm:sr-only">{m.move_title()}</span>
					</Button>
				{/snippet}
				{@render named(m.move_title(), move)}
				{#snippet resubmitButton(props: Record<string, unknown>)}
					<Button
						{...mergeProps(props, { onclick: startResubmit })}
						variant="outline"
						class="max-sm:w-11 max-sm:px-0"
					>
						<AlarmClock aria-hidden="true" />
						<span class="max-sm:sr-only">{m.document_resubmit()}</span>
					</Button>
				{/snippet}
				{@render named(m.document_resubmit(), resubmitButton)}
			{/if}
			{#if manageable}
				<DropdownMenu.Root>
					<DropdownMenu.Trigger>
						{#snippet child({ props })}
							<IconButton {...props} variant="outline" label={m.doc_more()}>
								<Ellipsis aria-hidden="true" />
							</IconButton>
						{/snippet}
					</DropdownMenu.Trigger>
					<DropdownMenu.Content align="end" class="w-60">
						{#if status === 'failed' && !heldForTrash(document.processing)}
							<DropdownMenu.Item disabled={busy} onSelect={retry}>
								<RotateCcw aria-hidden="true" />
								{m.retry_node()}
							</DropdownMenu.Item>
						{/if}
						{#if canReprocess}
							<DropdownMenu.Item
								disabled={busy}
								onSelect={startReprocess}
								aria-keyshortcuts={keyshortcuts(SHORTCUTS.documentReprocess)}
							>
								<RefreshCw aria-hidden="true" />
								{m.reprocess_title()}
								<ShortcutKeys shortcut={SHORTCUTS.documentReprocess} class="ml-auto" />
							</DropdownMenu.Item>
						{/if}
						{#if pagesEditable}
							<DropdownMenu.Item
								disabled={busy}
								onSelect={() => (editing = true)}
								aria-keyshortcuts={keyshortcuts(SHORTCUTS.documentPages)}
							>
								<FilePenLine aria-hidden="true" />
								{m.page_edit_menu()}
								<ShortcutKeys shortcut={SHORTCUTS.documentPages} class="ml-auto" />
							</DropdownMenu.Item>
						{/if}
						{#if replaceable}
							<DropdownMenu.Item disabled={busy} onSelect={() => upload?.start()}>
								<FileUp aria-hidden="true" />
								{m.version_upload()}
							</DropdownMenu.Item>
						{/if}
						{#if readable}
							<DropdownMenu.Item disabled={busy} onSelect={startVision}>
								<ScanText aria-hidden="true" />
								{m.vision_read()}
								{#if advice}
									<span class="ml-auto text-xs text-lane-yellow-foreground">
										{m.vision_recommended()}
									</span>
								{/if}
							</DropdownMenu.Item>
						{/if}
						<!-- Hide or show again; "In den Papierkorb" stands last, behind a line. -->
						<DropdownMenu.Item disabled={busy} onSelect={document.hidden ? unhide : hide}>
							{#if document.hidden}
								<Eye aria-hidden="true" />
								{m.document_unhide()}
							{:else}
								<EyeOff aria-hidden="true" />
								{m.document_hide()}
							{/if}
						</DropdownMenu.Item>
						<DropdownMenu.Separator />
						<DropdownMenu.Item
							variant="destructive"
							disabled={busy}
							onSelect={remove}
							aria-keyshortcuts={keyshortcuts(SHORTCUTS.documentDelete)}
						>
							<Trash2 aria-hidden="true" />
							{m.trash_move()}
							<ShortcutKeys shortcut={SHORTCUTS.documentDelete} class="ml-auto" />
						</DropdownMenu.Item>
					</DropdownMenu.Content>
				</DropdownMenu.Root>
			{/if}
		</div>
	</header>
	{#if document.trash}
		<TrashBanner
			{document}
			trash={document.trash}
			{users}
			onrestored={onchanged}
			onpurged={leave}
		/>
	{:else if document.hidden}
		<HiddenBanner
			id={document.id}
			title={document.title}
			hidden={document.hidden}
			{users}
			editable={manageable}
			onshown={onchanged}
		/>
	{/if}
</div>

{#if manageable}
	<ResubmitDialog
		bind:open={resubmitting}
		title={m.document_resubmit()}
		submitLabel={m.document_resubmit()}
		note={document.resubmission?.note ?? ''}
		rules={resubmissionRules}
		ruleHref={resubmissionRuleHref(document.space_id)}
		action={resubmit}
	/>
{/if}

{#if manageable}
	<PageEditor bind:open={editing} {document} onedited={edited} />
	<VersionUpload bind:this={upload} documentId={document.id} title={document.title} {onchanged} />
{/if}

<!-- An action whose name the phone hides: its name as a tooltip there; with a shortcut, its
     name and key wherever the key acts (`ShortcutKeys`). -->
{#snippet named(
	label: string,
	trigger: Snippet<[Record<string, unknown>]>,
	shortcut: Shortcut | undefined = undefined
)}
	<Tooltip.Root disabled={!phone.current && !hinted(shortcut)}>
		<Tooltip.Trigger>
			{#snippet child({ props })}
				{@render trigger({ ...props, 'aria-keyshortcuts': keyshortcuts(shortcut) })}
			{/snippet}
		</Tooltip.Trigger>
		<Tooltip.Content>
			{label}
			<ShortcutKeys {shortcut} plain class="ml-1.5" />
		</Tooltip.Content>
	</Tooltip.Root>
{/snippet}

<FormDialog
	bind:open={moveOpen}
	title={m.move_title()}
	description={m.move_hint()}
	submitLabel={m.move_title()}
	disabled={!target}
	action={move}
>
	<Field.Field>
		<Field.Label for="move-space">{m.field_space()}</Field.Label>
		<Select id="move-space" bind:value={target} options={targets} />
	</Field.Field>
</FormDialog>

{#if vision}
	<ConfirmDialog
		bind:open={visionOpen}
		title={m.vision_title()}
		description={[advice, m.vision_hint({ endpoint: vision.endpoint, model: vision.model })]
			.filter(Boolean)
			.join(' ')}
		confirmLabel={m.vision_read()}
		destructive={false}
		onconfirm={readWithVision}
	/>
{/if}

<FormDialog
	bind:open={reprocessOpen}
	title={m.reprocess_title()}
	description={m.reprocess_hint()}
	submitLabel={withVision ? m.reprocess_with_vision() : m.reprocess_title()}
	shortSubmitLabel={m.reprocess_title()}
	action={reprocess}
>
	<ReprocessFields
		id="reprocess-node"
		{nodes}
		bind:fromNode
		note={askVision ? (readable && vision ? null : lost) : bySetting}
	>
		{#if askVision && readable && vision}
			<div class="flex flex-col gap-1.5">
				<Choice bind:checked={visionAgain} class="font-medium">
					{m.reprocess_vision_again()}
				</Choice>
				<p class="pl-6 text-sm text-muted-foreground">
					{visionAgain ? m.vision_hint({ endpoint: vision.endpoint, model: vision.model }) : lost}
				</p>
			</div>
		{/if}
	</ReprocessFields>
</FormDialog>
