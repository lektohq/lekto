<script lang="ts">
	import PlugZap from '@lucide/svelte/icons/plug-zap';
	import RefreshCw from '@lucide/svelte/icons/refresh-cw';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { ChannelDialog } from '#lib/channel-dialog.svelte.ts';
	import DateInput from '#lib/components/DateInput.svelte';
	import EditorShell from '#lib/components/EditorShell.svelte';
	import HintLabel from '#lib/components/HintLabel.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import MultiPicker from '#lib/components/MultiPicker.svelte';
	import SearchSelect from '#lib/components/SearchSelect.svelte';
	import Select from '#lib/components/Select.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import { describeError } from '#lib/errors.ts';
	import { isoDayLocal } from '#lib/dates.ts';
	import { formatDate, formatNumber } from '#lib/i18n.ts';
	import {
		complete,
		createBody,
		folderLabel,
		formOf,
		LIMITS,
		patchBody,
		portAfter,
		testBody,
		type ConnectionTest,
		type FetchStart,
		type Mailbox,
		type MailboxForm,
		type MailSecurity,
		PORT_DIGITS
	} from '#lib/mailboxes.ts';
	import type { DocumentType, UserName } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { reasonText } from '#lib/reasons.ts';
	import { serverDay } from '#lib/server-day.svelte.ts';
	import ChannelSchedule from './ChannelSchedule.svelte';
	import { TONE_TEXT } from '#lib/tones.ts';

	// The dialog of a mailbox in two parts:
	// "Verbindung", where Lekto signs in and the test of the connection that lists the folders,
	// and "Abruf": the folders to pick from, then two rows of two: how often and what a mail no
	// rule takes brings in, which mails it fetches and the type of a mail's text. A new mailbox starts at the connection
	// and goes on to the fetching once a test found the folders. One save stores both parts. The
	// password is never shown again: left empty, the stored one stays. Deleting is in the footer.
	// What it shares with an intake folder's dialog is `ChannelDialog`.
	let {
		open = $bindable(false),
		mailbox,
		onsaved,
		ondeleted
	}: {
		open?: boolean;
		/** The mailbox to change; null for a new one. */
		mailbox: Mailbox | null;
		/** After saving: the changed one as the API answered, null for a new one. */
		onsaved: (changed: Mailbox | null) => void;
		/** After deleting it from the footer: the one the dialog showed is gone. */
		ondeleted: (id: string) => void;
	} = $props();

	let users = $state<UserName[]>([]);
	let types = $state<DocumentType[]>([]);
	let choicesProblem = $state<string | null>(null);
	let part = $state<'connection' | 'fetch'>('connection');

	const PARTS = [
		{ value: 'connection', label: m.mailbox_part_connection() },
		{ value: 'fetch', label: m.mailbox_part_fetch() }
	];

	const creating = $derived(mailbox === null);
	const title = $derived(
		mailbox ? m.mailbox_edit_title({ name: mailbox.name }) : m.mailbox_new_title()
	);

	// The form, the test of the connection, "Jetzt abrufen", saving and deleting. What a test
	// found says nothing of another connection: a change of one of the fields it asks with
	// forgets it.
	const dialog = new ChannelDialog<Mailbox, MailboxForm, ConnectionTest>({
		channel: () => mailbox,
		open: () => open,
		close: () => (open = false),
		formOf,
		onstart: () => {
			part = 'connection';
			void loadChoices();
		},
		create: (form) => unwrap(api.POST('/api/v1/mailboxes', { body: createBody(form) })),
		patch: (id, form) =>
			unwrap(
				api.PATCH('/api/v1/mailboxes/{id}', {
					params: { path: { id } },
					body: patchBody(form)
				})
			),
		remove: (id) => unwrap(api.DELETE('/api/v1/mailboxes/{id}', { params: { path: { id } } })),
		run: (id) => unwrap(api.POST('/api/v1/mailboxes/{id}/fetch', { params: { path: { id } } })),
		queued: () => m.mailbox_fetch_queued(),
		test: (form, id) => unwrap(api.POST('/api/v1/mailboxes/test', { body: testBody(form, id) })),
		// A new mailbox goes on to its folders once the test found them.
		tested: (found) => {
			if (creating && !found.error) part = 'fetch';
		},
		onsaved: (changed) => onsaved(changed),
		ondeleted: (id) => ondeleted(id)
	});

	/** The people and types the part "Abruf" chooses from; a failure shows there. */
	async function loadChoices() {
		choicesProblem = null;
		try {
			[users, types] = await Promise.all([
				unwrap(api.GET('/api/v1/users')),
				unwrap(api.GET('/api/v1/document-types'))
			]);
		} catch (error) {
			choicesProblem = describeError(error);
		}
	}

	const SECURITIES: { value: MailSecurity; label: string }[] = [
		{ value: 'tls', label: m.mail_security_tls() },
		{ value: 'starttls', label: m.mail_security_starttls() },
		{ value: 'none', label: m.mail_security_none() }
	];

	// Which mails, in one choice: from the day of setting up (a new mailbox:
	// today), from a day picked under it, or every unread one, however old.
	const STARTS = $derived([
		{
			value: 'since_setup',
			label: mailbox
				? m.mail_start_since_setup({ day: formatDate(mailbox.created_at) })
				: m.mail_start_since_today()
		},
		{ value: 'since_date', label: m.mail_start_since_date() },
		{ value: 'unread', label: m.mail_start_unread() }
	]);

	/** The folders to pick from: those the test found, and those chosen already. */
	const folders = $derived(
		[...new Set([...(dialog.found?.folders ?? []), ...dialog.form.folders])].map((name) => ({
			value: name,
			label: folderLabel(name)
		}))
	);

	/** A day to start from begins at the day of setting up (a new mailbox: today). */
	function startChanged(value: string) {
		dialog.form.start = value as FetchStart;
		if (dialog.form.start === 'since_date' && dialog.form.since === '') {
			dialog.form.since = mailbox ? isoDayLocal(new Date(mailbox.created_at)) : serverDay.today();
		}
	}

	function securityChanged(value: string) {
		const security = value as MailSecurity;
		dialog.form.port = portAfter(dialog.form, security);
		dialog.form.security = security;
		dialog.forgetTest();
	}

	const testable = $derived(
		dialog.form.host.trim() !== '' &&
			dialog.form.username.trim() !== '' &&
			dialog.form.port !== '' &&
			(dialog.form.password !== '' || !creating)
	);
</script>

<EditorShell
	bind:open
	{title}
	shortTitle={m.mailbox_short()}
	submitLabel={creating ? m.create() : m.save()}
	disabled={!complete(dialog.form, creating)}
	action={dialog.save}
	ondelete={mailbox ? dialog.remove : undefined}
	deleteTitle={mailbox ? m.mailbox_delete_title({ name: mailbox.name }) : ''}
	deleteDescription={m.mailbox_delete_description()}
	tabs={PARTS}
	bind:tab={() => part, (value) => (part = value as 'connection' | 'fetch')}
	fixed
>
	<div class={['flex flex-col gap-4', part !== 'connection' && 'hidden']}>
		<Field.Field>
			<Field.Label for="mailbox-name">{m.field_name()}</Field.Label>
			<Input id="mailbox-name" bind:value={dialog.form.name} maxlength={LIMITS.name} />
		</Field.Field>
		<div class="grid gap-4 sm:grid-cols-[minmax(0,1fr)_6rem_10rem]">
			<Field.Field>
				<Field.Label for="mailbox-host">{m.mail_host()}</Field.Label>
				<Input
					id="mailbox-host"
					bind:value={dialog.form.host}
					oninput={dialog.forgetTest}
					maxlength={LIMITS.host}
					autocomplete="off"
					spellcheck={false}
					placeholder={m.mail_host_placeholder()}
				/>
			</Field.Field>
			<Field.Field>
				<Field.Label for="mailbox-port">{m.mail_port()}</Field.Label>
				<Input
					id="mailbox-port"
					bind:value={dialog.form.port}
					oninput={dialog.forgetTest}
					inputmode="numeric"
					maxlength={PORT_DIGITS}
				/>
			</Field.Field>
			<Field.Field>
				<HintLabel for="mailbox-security" label={m.mail_security()} hint={m.mail_security_hint()} />
				<Select
					id="mailbox-security"
					value={dialog.form.security}
					options={SECURITIES}
					onchange={securityChanged}
				/>
			</Field.Field>
		</div>
		<div class="grid gap-4 sm:grid-cols-2">
			<Field.Field>
				<Field.Label for="mailbox-username">{m.mail_username()}</Field.Label>
				<Input
					id="mailbox-username"
					bind:value={dialog.form.username}
					oninput={dialog.forgetTest}
					maxlength={LIMITS.username}
					autocomplete="off"
					autocapitalize="none"
					autocorrect="off"
					spellcheck={false}
				/>
			</Field.Field>
			<Field.Field>
				<HintLabel for="mailbox-password" label={m.mail_password()} hint={m.mail_password_hint()} />
				<Input
					id="mailbox-password"
					type="password"
					bind:value={dialog.form.password}
					oninput={dialog.forgetTest}
					maxlength={LIMITS.password}
					autocomplete="new-password"
					placeholder={creating ? undefined : m.mail_password_stored()}
					aria-describedby={creating ? undefined : 'mailbox-password-note'}
				/>
				{#if !creating}
					<Field.Description id="mailbox-password-note">{m.mail_password_keep()}</Field.Description>
				{/if}
			</Field.Field>
		</div>
		<div class="flex flex-wrap items-center gap-3">
			<Button
				type="button"
				variant="outline"
				disabled={!testable || dialog.testing}
				onclick={dialog.test}
			>
				<PlugZap aria-hidden="true" />
				{m.mail_test()}
			</Button>
			{#if mailbox?.enabled}
				<Button type="button" variant="outline" disabled={dialog.running} onclick={dialog.runNow}>
					<RefreshCw aria-hidden="true" />
					{m.mailbox_fetch()}
				</Button>
			{/if}
			<p role="status" class="text-sm">
				{#if dialog.testing}
					<span class="text-muted-foreground">{m.mail_testing()}</span>
				{:else if dialog.problem}
					<span class="text-destructive">{dialog.problem}</span>
				{:else if dialog.found?.error}
					<span class="text-destructive">{reasonText(dialog.found.error)}</span>
				{:else if dialog.found}
					<span class={TONE_TEXT.green}>
						{m.mail_test_ok({ count: formatNumber(dialog.found.folders.length) })}
					</span>
					{#if !dialog.found.own_keywords}
						<span class="text-muted-foreground">{m.mail_test_no_own_keywords()}</span>
					{/if}
				{/if}
			</p>
		</div>
	</div>
	<div class={['flex flex-col gap-4', part !== 'fetch' && 'hidden']}>
		{#if choicesProblem}
			<LoadProblem problem={choicesProblem} onretry={loadChoices} />
		{/if}
		<Field.Field>
			<HintLabel id="mailbox-folders-label" label={m.mail_folders()} hint={m.mail_folders_hint()} />
			<MultiPicker
				id="mailbox-folders"
				label={m.mail_folders()}
				options={folders}
				selected={dialog.form.folders}
				onchange={(chosen) => (dialog.form.folders = chosen)}
				max={LIMITS.folders}
				full={m.mail_folders_max({ max: formatNumber(LIMITS.folders) })}
			/>
		</Field.Field>
		<div class="grid gap-4 sm:grid-cols-2">
			<ChannelSchedule
				id="mailbox"
				bind:interval={dialog.form.interval}
				bind:fallback={dialog.form.fallback}
				{users}
				fallbackHint={m.mail_fallback_hint()}
			/>
			<Field.Field>
				<HintLabel for="mailbox-start" label={m.mail_start()} hint={m.mail_start_hint()} />
				<Select
					id="mailbox-start"
					value={dialog.form.start}
					options={STARTS}
					onchange={startChanged}
				/>
				{#if dialog.form.start === 'since_date'}
					<DateInput label={m.mail_start_day()} bind:value={dialog.form.since} />
				{/if}
			</Field.Field>
			<Field.Field>
				<HintLabel
					for="mailbox-body-type"
					label={m.mail_body_type()}
					hint={m.mail_body_type_hint()}
				/>
				<SearchSelect
					id="mailbox-body-type"
					title={m.picker_title_type()}
					bind:value={dialog.form.bodyTypeId}
					options={types.map((entry) => ({ value: entry.id, label: entry.name }))}
					placeholder={m.mail_body_type_open()}
					noneLabel={m.mail_body_type_open()}
				/>
			</Field.Field>
		</div>
	</div>
</EditorShell>
