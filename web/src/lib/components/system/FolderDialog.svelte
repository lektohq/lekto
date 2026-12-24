<script lang="ts">
	import FolderSearch from '@lucide/svelte/icons/folder-search';
	import RefreshCw from '@lucide/svelte/icons/refresh-cw';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { ChannelDialog } from '#lib/channel-dialog.svelte.ts';
	import EditorShell from '#lib/components/EditorShell.svelte';
	import HintLabel from '#lib/components/HintLabel.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import Select from '#lib/components/Select.svelte';
	import SwitchRow from '#lib/components/SwitchRow.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import { describeError } from '#lib/errors.ts';
	import {
		checkBody,
		checkFine,
		checkText,
		complete,
		createBody,
		formOf,
		LIMITS,
		patchBody,
		type AfterTaking,
		type FolderForm,
		type IntakeFolder,
		type PathCheck
	} from '#lib/intake-folders.ts';
	import type { UserName } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { session } from '#lib/session.svelte.ts';
	import ChannelSchedule from './ChannelSchedule.svelte';
	import { TONE_TEXT } from '#lib/tones.ts';

	// The dialog of an intake folder in two parts, as a mailbox's:
	// "Ordner": its name, its path in the container, what becomes of a taken file (deleted, or
	// moved to a target), where a file goes that Lekto cannot take, and "Ordner prüfen" with a
	// line for each of these paths; "Einlesen": its subfolders too, how often, and what a file
	// no rule takes brings in. One save stores both parts. Deleting is in the footer. The
	// explanations stand behind the info buttons of the labels. Where it is and what becomes
	// of a taken file only an admin sets (`set_intake_files`): anyone else sees them. What it
	// shares with a mailbox's dialog is `ChannelDialog`.
	let {
		open = $bindable(false),
		folder,
		onsaved,
		ondeleted
	}: {
		open?: boolean;
		/** The folder to change; null for a new one. */
		folder: IntakeFolder | null;
		/** After saving: the changed one as the API answered, null for a new one. */
		onsaved: (changed: IntakeFolder | null) => void;
		/** After deleting it from the footer: the one the dialog showed is gone. */
		ondeleted: (id: string) => void;
	} = $props();

	let users = $state<UserName[]>([]);
	let usersProblem = $state<string | null>(null);
	let part = $state<'folder' | 'reading'>('folder');

	const PARTS = [
		{ value: 'folder', label: m.folder_part_folder() },
		{ value: 'reading', label: m.folder_part_reading() }
	];
	const AFTERS: { value: AfterTaking; label: string }[] = [
		{ value: 'delete', label: m.folder_after_choice_delete() },
		{ value: 'move', label: m.folder_after_choice_move() }
	];

	const creating = $derived(folder === null);
	const title = $derived(
		folder ? m.folder_edit_title({ name: folder.name }) : m.folder_new_title()
	);

	// The form, the check of its paths, "Jetzt einlesen", saving and deleting. What the check
	// found says nothing of other paths: a change of one of them forgets it.
	const dialog = new ChannelDialog<IntakeFolder, FolderForm, PathCheck[]>({
		channel: () => folder,
		open: () => open,
		close: () => (open = false),
		formOf,
		onstart: () => {
			part = 'folder';
			void loadUsers();
		},
		create: (form) => unwrap(api.POST('/api/v1/intake-folders', { body: createBody(form) })),
		patch: (id, form) =>
			unwrap(
				api.PATCH('/api/v1/intake-folders/{id}', {
					params: { path: { id } },
					body: patchBody(form)
				})
			),
		remove: (id) => unwrap(api.DELETE('/api/v1/intake-folders/{id}', { params: { path: { id } } })),
		run: (id) => unwrap(api.POST('/api/v1/intake-folders/{id}/scan', { params: { path: { id } } })),
		queued: () => m.folder_scan_queued(),
		test: (form, id) =>
			unwrap(api.POST('/api/v1/intake-folders/check', { body: checkBody(form, id) })),
		onsaved: (changed) => onsaved(changed),
		ondeleted: (id) => ondeleted(id)
	});

	/** The people the fallback chooses from; a failure shows in the part "Einlesen". */
	async function loadUsers() {
		usersProblem = null;
		try {
			users = await unwrap(api.GET('/api/v1/users'));
		} catch (error) {
			usersProblem = describeError(error);
		}
	}

	const admin = $derived(session.isAdmin);
</script>

<EditorShell
	bind:open
	{title}
	shortTitle={m.folder_short()}
	submitLabel={creating ? m.create() : m.save()}
	disabled={!complete(dialog.form)}
	action={dialog.save}
	ondelete={folder ? dialog.remove : undefined}
	deleteTitle={folder ? m.folder_delete_title({ name: folder.name }) : ''}
	deleteDescription={m.folder_delete_description()}
	tabs={PARTS}
	bind:tab={() => part, (value) => (part = value as 'folder' | 'reading')}
	fixed
>
	<div class={['flex flex-col gap-4', part !== 'folder' && 'hidden']}>
		<Field.Field>
			<Field.Label for="folder-name">{m.field_name()}</Field.Label>
			<Input id="folder-name" bind:value={dialog.form.name} maxlength={LIMITS.name} />
		</Field.Field>
		<Field.Field>
			<HintLabel for="folder-path" label={m.folder_path()} hint={m.folder_path_hint()} />
			<Input
				id="folder-path"
				bind:value={dialog.form.path}
				oninput={dialog.forgetTest}
				maxlength={LIMITS.path}
				autocomplete="off"
				spellcheck={false}
				placeholder={m.folder_path_placeholder()}
				class="font-mono"
				disabled={!admin}
			/>
			{#if !admin}
				<Field.Description>{m.folder_paths_admin_only()}</Field.Description>
			{/if}
		</Field.Field>
		<div class="grid gap-4 sm:grid-cols-2">
			<Field.Field>
				<HintLabel for="folder-after" label={m.folder_after()} hint={m.folder_after_hint()} />
				<Select
					id="folder-after"
					bind:value={dialog.form.after}
					options={AFTERS}
					onchange={dialog.forgetTest}
					disabled={!admin}
				/>
			</Field.Field>
			{#if dialog.form.after === 'move'}
				<Field.Field>
					<HintLabel
						for="folder-move-to"
						label={m.folder_move_to()}
						hint={m.folder_move_to_hint()}
					/>
					<Input
						id="folder-move-to"
						bind:value={dialog.form.moveTo}
						oninput={dialog.forgetTest}
						maxlength={LIMITS.path}
						autocomplete="off"
						spellcheck={false}
						class="font-mono"
						disabled={!admin}
					/>
				</Field.Field>
			{/if}
		</div>
		<Field.Field>
			<HintLabel
				for="folder-failed-to"
				label={m.folder_failed_to()}
				hint={m.folder_failed_to_hint()}
			/>
			<Input
				id="folder-failed-to"
				bind:value={dialog.form.failedTo}
				oninput={dialog.forgetTest}
				maxlength={LIMITS.path}
				autocomplete="off"
				spellcheck={false}
				class="font-mono"
				disabled={!admin}
			/>
		</Field.Field>
		<div class="flex flex-wrap items-center gap-3">
			<Button
				type="button"
				variant="outline"
				disabled={!dialog.form.path.trim() || dialog.testing}
				onclick={dialog.test}
			>
				<FolderSearch aria-hidden="true" />
				{m.folder_check()}
			</Button>
			{#if folder?.enabled}
				<Button type="button" variant="outline" disabled={dialog.running} onclick={dialog.runNow}>
					<RefreshCw aria-hidden="true" />
					{m.folder_scan()}
				</Button>
			{/if}
		</div>
		<div role="status" class="flex flex-col gap-1 text-sm">
			{#if dialog.testing}
				<span class="text-muted-foreground">{m.folder_checking()}</span>
			{:else if dialog.problem}
				<span class="text-destructive">{dialog.problem}</span>
			{:else if dialog.found}
				{#each dialog.found as item (item.role)}
					<span>
						<span class="font-mono">{item.path}</span>:
						<span class={checkFine(item) ? TONE_TEXT.green : 'text-destructive'}>
							{checkText(item)}
						</span>
					</span>
				{/each}
			{/if}
		</div>
	</div>
	<div class={['flex flex-col gap-4', part !== 'reading' && 'hidden']}>
		{#if usersProblem}
			<LoadProblem problem={usersProblem} onretry={loadUsers} />
		{/if}
		<SwitchRow
			bind:checked={dialog.form.recursive}
			label={m.folder_recursive_label()}
			line={m.folder_recursive_line()}
			hint={m.folder_recursive_hint()}
		/>
		<div class="grid gap-4 sm:grid-cols-2">
			<ChannelSchedule
				id="folder"
				bind:interval={dialog.form.interval}
				bind:fallback={dialog.form.fallback}
				{users}
				fallbackHint={m.folder_fallback_hint()}
			/>
		</div>
	</div>
</EditorShell>
