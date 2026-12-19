<script lang="ts">
	import { untrack } from 'svelte';
	import FolderSearch from '@lucide/svelte/icons/folder-search';
	import RefreshCw from '@lucide/svelte/icons/refresh-cw';
	import { toast } from 'svelte-sonner';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import EditorShell from '#lib/components/EditorShell.svelte';
	import HintLabel from '#lib/components/HintLabel.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import Select from '#lib/components/Select.svelte';
	import SwitchRow from '#lib/components/SwitchRow.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import { describeError, reportError } from '#lib/errors.ts';
	import {
		fallbackChoice,
		fallbackOptions,
		intervalOptions,
		takesForOther
	} from '#lib/intake-channels.ts';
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

	// The dialog of an intake folder in two parts, as a mailbox's:
	// "Ordner": its name, its path in the container, what becomes of a taken file (deleted, or
	// moved to a target), where a file goes that Lekto cannot take, and "Ordner prüfen" with a
	// line for each of these paths; "Einlesen": its subfolders too, how often, and what a file
	// no rule takes brings in. One save stores both parts. Deleting is in the footer. The
	// explanations stand behind the info buttons of the labels. The paths only an admin sets,
	// and a fallback for another person only an admin chooses or changes (`set_intake_paths`,
	// `take_for_others`): anyone else sees them, and themselves alone to choose.
	let {
		open = $bindable(false),
		folder,
		onsaved,
		ondeleted
	}: {
		open?: boolean;
		/** The folder to change; null for a new one. */
		folder: IntakeFolder | null;
		/** After saving: a new or changed one. */
		onsaved: () => Promise<void> | void;
		/** After deleting it from the footer: the one the dialog shows is gone. */
		ondeleted: () => Promise<void> | void;
	} = $props();

	let form = $state<FolderForm>(formOf(null));
	let users = $state<UserName[]>([]);
	let usersProblem = $state<string | null>(null);
	let checking = $state(false);
	let checked = $state<PathCheck[] | null>(null);
	let checkProblem = $state<string | null>(null);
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

	// The form starts when the dialog opens, and for another folder; the same folder as a new
	// object (the page reads it anew after every run) keeps what is being typed.
	const folderId = $derived(folder?.id ?? null);
	$effect(() => {
		void folderId;
		if (!open) return;
		untrack(() => {
			form = formOf(folder);
			part = 'folder';
			forgetCheck();
			void loadUsers();
		});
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
	const fallbacks = $derived(
		fallbackOptions(users, form.fallback, admin ? undefined : (session.user?.id ?? ''))
	);
	/** A fallback for another person: only an admin changes it. */
	const fallbackFixed = $derived(!admin && takesForOther(fallbackChoice(folder), session.user?.id));

	// The latest check: what answers an earlier one, or one the form has left behind, is dropped.
	let latestCheck = 0;

	/** What a check found says nothing of other paths: forget it when one of them changes. */
	function forgetCheck() {
		latestCheck += 1;
		checking = false;
		checked = null;
		checkProblem = null;
	}

	async function check() {
		forgetCheck();
		const mine = latestCheck;
		checking = true;
		try {
			const found = await unwrap(
				api.POST('/api/v1/intake-folders/check', { body: checkBody(form, folderId) })
			);
			if (mine === latestCheck) checked = found;
		} catch (error) {
			if (mine === latestCheck) checkProblem = describeError(error);
		} finally {
			if (mine === latestCheck) checking = false;
		}
	}

	let scanning = $state(false);

	/** The next run at once (a stored folder that is not paused). */
	async function scanNow() {
		if (!folder) return;
		scanning = true;
		try {
			await unwrap(
				api.POST('/api/v1/intake-folders/{id}/scan', { params: { path: { id: folder.id } } })
			);
			toast.success(m.folder_scan_queued());
		} catch (error) {
			reportError(error);
		} finally {
			scanning = false;
		}
	}

	async function save() {
		if (folder) {
			await unwrap(
				api.PATCH('/api/v1/intake-folders/{id}', {
					params: { path: { id: folder.id } },
					body: patchBody(form)
				})
			);
		} else {
			await unwrap(api.POST('/api/v1/intake-folders', { body: createBody(form) }));
		}
		await onsaved();
	}

	async function remove() {
		if (!folder) return;
		await unwrap(
			api.DELETE('/api/v1/intake-folders/{id}', { params: { path: { id: folder.id } } })
		);
		open = false;
		await ondeleted();
	}
</script>

<EditorShell
	bind:open
	{title}
	shortTitle={m.folder_short()}
	submitLabel={creating ? m.create() : m.save()}
	disabled={!complete(form)}
	action={save}
	ondelete={folder ? remove : undefined}
	deleteTitle={folder ? m.folder_delete_title({ name: folder.name }) : ''}
	deleteDescription={m.folder_delete_description()}
	tabs={PARTS}
	bind:tab={() => part, (value) => (part = value as 'folder' | 'reading')}
	fixed
>
	<div class={['flex flex-col gap-4', part !== 'folder' && 'hidden']}>
		<Field.Field>
			<Field.Label for="folder-name">{m.field_name()}</Field.Label>
			<Input id="folder-name" bind:value={form.name} maxlength={LIMITS.name} />
		</Field.Field>
		<Field.Field>
			<HintLabel for="folder-path" label={m.folder_path()} hint={m.folder_path_hint()} />
			<Input
				id="folder-path"
				bind:value={form.path}
				oninput={forgetCheck}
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
				<Select id="folder-after" bind:value={form.after} options={AFTERS} onchange={forgetCheck} />
			</Field.Field>
			{#if form.after === 'move'}
				<Field.Field>
					<HintLabel
						for="folder-move-to"
						label={m.folder_move_to()}
						hint={m.folder_move_to_hint()}
					/>
					<Input
						id="folder-move-to"
						bind:value={form.moveTo}
						oninput={forgetCheck}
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
				bind:value={form.failedTo}
				oninput={forgetCheck}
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
				disabled={!form.path.trim() || checking}
				onclick={check}
			>
				<FolderSearch aria-hidden="true" />
				{m.folder_check()}
			</Button>
			{#if folder?.enabled}
				<Button type="button" variant="outline" disabled={scanning} onclick={scanNow}>
					<RefreshCw aria-hidden="true" />
					{m.folder_scan()}
				</Button>
			{/if}
		</div>
		<div role="status" class="flex flex-col gap-1 text-sm">
			{#if checking}
				<span class="text-muted-foreground">{m.folder_checking()}</span>
			{:else if checkProblem}
				<span class="text-destructive">{checkProblem}</span>
			{:else if checked}
				{#each checked as item (item.role)}
					<span>
						<span class="font-mono">{item.path}</span>:
						<span class={checkFine(item) ? 'text-lane-green-foreground' : 'text-destructive'}>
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
			bind:checked={form.recursive}
			label={m.folder_recursive_label()}
			line={m.folder_recursive_line()}
			hint={m.folder_recursive_hint()}
		/>
		<div class="grid gap-4 sm:grid-cols-2">
			<Field.Field>
				<Field.Label for="folder-interval">{m.mail_interval()}</Field.Label>
				<Select
					id="folder-interval"
					bind:value={form.interval}
					options={intervalOptions(Number(form.interval))}
				/>
			</Field.Field>
			<Field.Field>
				<HintLabel
					for="folder-fallback"
					label={m.mail_fallback()}
					hint={m.folder_fallback_hint()}
				/>
				<Select
					id="folder-fallback"
					bind:value={form.fallback}
					options={fallbacks}
					disabled={fallbackFixed}
				/>
				{#if fallbackFixed}
					<Field.Description>{m.intake_takes_for_admin_only()}</Field.Description>
				{/if}
			</Field.Field>
		</div>
	</div>
</EditorShell>
