<script lang="ts">
	import { untrack } from 'svelte';
	import LogIn from '@lucide/svelte/icons/log-in';
	import PlugZap from '@lucide/svelte/icons/plug-zap';
	import RefreshCw from '@lucide/svelte/icons/refresh-cw';
	import { toast } from 'svelte-sonner';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { ChannelDialog } from '#lib/channel-dialog.svelte.ts';
	import DateInput from '#lib/components/DateInput.svelte';
	import EditorShell from '#lib/components/EditorShell.svelte';
	import HintLabel from '#lib/components/HintLabel.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import MultiPicker from '#lib/components/MultiPicker.svelte';
	import SearchSelect from '#lib/components/SearchSelect.svelte';
	import SecretField from '#lib/components/SecretField.svelte';
	import Select from '#lib/components/Select.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import { describeError, reportError } from '#lib/errors.ts';
	import { isoDayLocal } from '#lib/dates.ts';
	import { formatDate, formatNumber } from '#lib/i18n.ts';
	import { signInAtProvider } from '#lib/mail-sign-in.ts';
	import {
		accessLost,
		complete,
		createBody,
		folderLabel,
		formOf,
		LIMITS,
		needsSignIn,
		passwordStored,
		patchBody,
		portAfter,
		PROVIDER_NAMES,
		secretStored,
		serverKnown,
		testBody,
		type ConnectionTest,
		type FetchStart,
		type Mailbox,
		type MailboxForm,
		type MailSecurity,
		type Way,
		PORT_DIGITS
	} from '#lib/mailboxes.ts';
	import type { DocumentType, UserName } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { reasonText } from '#lib/reasons.ts';
	import { serverDay } from '#lib/server-day.svelte.ts';
	import { stillHere } from '#lib/still-here.ts';
	import ChannelSchedule from './ChannelSchedule.svelte';
	import { TONE_TEXT } from '#lib/tones.ts';

	// The dialog of a mailbox in two parts:
	// "Verbindung", how and where Lekto signs in and the test of the connection that lists the
	// folders, and "Abruf": the folders to pick from, then two rows of two: how often and what a
	// mail no rule takes brings in, which mails it fetches and the type of a mail's text. A new
	// mailbox starts at the connection and goes on to the fetching once a test found the folders.
	// One save stores both parts. The password and the client secret are never shown again: left
	// empty, the stored one stays. Deleting is in the footer.
	// With a provider (OAuth) someone signs in there before Lekto fetches: the submit saves and
	// then leads the browser to the provider wherever that is needed (`needsSignIn`). The test and
	// "Jetzt abrufen" wait for it.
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
	/** Where a provider sends the browser back; null without `LEKTO_PUBLIC_URL`. */
	let redirectUri = $state<string | null>();
	let redirectProblem = $state<string | null>(null);

	const PARTS = [
		{ value: 'connection', label: m.mailbox_part_connection() },
		{ value: 'fetch', label: m.mailbox_part_fetch() }
	];

	const creating = $derived(mailbox === null);
	const title = $derived(mailbox ? m.mailbox_edit_title({ name: mailbox.name }) : m.mailbox_new());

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
		create: async (form) => {
			const signs = signsIn;
			const still = here();
			const made = await unwrap(api.POST('/api/v1/mailboxes', { body: createBody(form) }));
			if (signs) await signIn(made, still);
		},
		patch: async (id, form) => {
			const signs = signsIn;
			const still = here();
			const changed = await unwrap(
				api.PATCH('/api/v1/mailboxes/{id}', {
					params: { path: { id } },
					body: patchBody(form)
				})
			);
			if (signs) await signIn(changed, still);
			return changed;
		},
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

	async function loadRedirectUri() {
		redirectProblem = null;
		try {
			redirectUri = (await unwrap(api.GET('/api/v1/mailboxes/oauth'))).redirect_uri;
		} catch (error) {
			redirectProblem = describeError(error);
		}
	}

	const WAYS: { value: Way; label: string }[] = [
		{ value: 'password', label: m.mail_password() },
		{ value: 'google', label: PROVIDER_NAMES.google },
		{ value: 'microsoft', label: PROVIDER_NAMES.microsoft },
		{ value: 'custom', label: m.mail_way_custom() }
	];
	const way = $derived(dialog.form.way);
	const oauth = $derived(way !== 'password');
	$effect(() => {
		if (open && oauth && untrack(() => redirectUri === undefined)) void loadRedirectUri();
	});

	/** Whether the submit leads on to the provider; without a way back it only saves. */
	const needed = $derived(needsSignIn(dialog.form, mailbox));
	const signsIn = $derived(needed && redirectUri !== null);
	const submitLabel = $derived.by(() => {
		if (!signsIn) return creating ? m.create() : m.save();
		if (!creating)
			return mailbox?.oauth?.signed_in_at
				? m.mail_save_and_sign_in_again()
				: m.mail_save_and_sign_in();
		return way === 'google' || way === 'microsoft'
			? m.mail_create_and_sign_in({ provider: PROVIDER_NAMES[way] })
			: m.mail_create_and_sign_in_custom();
	});

	/** The stored mailbox's sign-in, over the form while that still signs in the same way. */
	const access = $derived(mailbox?.oauth?.provider === way ? mailbox.oauth : null);
	const lost = $derived(accessLost(mailbox));

	const here = stillHere(() => open && (mailbox?.id ?? 'new'));
	/** To the provider, unless the person went on meanwhile. The mailbox is stored by now: that
	 * nobody signed in, or that it failed, shows as a toast. */
	async function signIn({ id, name }: Pick<Mailbox, 'id' | 'name'>, still: () => boolean) {
		try {
			if (still() && (await signInAtProvider(id, still))) return;
			toast.warning(m.mail_sign_in_left({ name }));
		} catch (error) {
			reportError(error);
		}
	}

	let signingIn = $state(false);
	let shell = $state<EditorShell | null>(null);
	/** "Neu anmelden" where the access still counts: what was typed is stored first. Whoever comes
	 * back without having signed in finds the dialog as it opens. */
	async function signInAgain() {
		if (!mailbox) return;
		const still = here();
		const { id } = mailbox;
		const { name } = dialog.form;
		signingIn = true;
		try {
			if (await dialog.saveOpen()) shell?.stored();
			await signIn({ id, name }, still);
		} catch (error) {
			reportError(error);
		} finally {
			signingIn = false;
		}
	}

	function wayChanged(value: string) {
		dialog.form.way = value as Way;
		// Never without encryption with an access.
		if (oauth && dialog.form.security === 'none') securityChanged('tls');
		dialog.forgetTest();
	}

	const SECURITIES: { value: MailSecurity; label: string }[] = [
		{ value: 'tls', label: m.mail_security_tls() },
		{ value: 'starttls', label: m.mail_security_starttls() },
		{ value: 'none', label: m.mail_security_none() }
	];
	const securities = $derived(
		oauth ? SECURITIES.filter(({ value }) => value !== 'none') : SECURITIES
	);

	// Which mails, in one choice: from the day of setting up (a new mailbox:
	// today), from a day picked under it, every unread one or every one, however old.
	const STARTS = $derived([
		{
			value: 'since_setup',
			label: mailbox
				? m.mail_start_since_setup({ day: formatDate(mailbox.created_at) })
				: m.mail_start_since_today()
		},
		{ value: 'since_date', label: m.mail_start_since_date() },
		{ value: 'unread', label: m.mail_start_unread() },
		{ value: 'all', label: m.mail_start_all() }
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
		oauth ||
			(dialog.form.host.trim() !== '' &&
				dialog.form.username.trim() !== '' &&
				dialog.form.port !== '' &&
				(dialog.form.password !== '' || passwordStored(dialog.form, mailbox)))
	);

	/** The help of a secret: that it is never shown, and that empty keeps the stored one. */
	const secretHint = (hint: string, stored: boolean) =>
		stored ? `${hint} ${m.mail_password_keep()}` : hint;
</script>

<EditorShell
	bind:this={shell}
	bind:open
	{title}
	shortTitle={m.mailbox_short()}
	{submitLabel}
	shortSubmitLabel={signsIn ? m.mail_sign_in() : undefined}
	disabled={!complete(dialog.form, mailbox)}
	action={dialog.save}
	ondelete={mailbox ? dialog.remove : undefined}
	deleteTitle={mailbox ? m.mailbox_delete_title({ name: mailbox.name }) : ''}
	deleteDescription={m.mailbox_delete_description()}
	tabs={PARTS}
	bind:tab={() => part, (value) => (part = value as 'connection' | 'fetch')}
	fixed
>
	<div class={['flex flex-col gap-4', part !== 'connection' && 'hidden']}>
		{#if access}
			<div class="flex min-h-8 flex-wrap items-center gap-x-3 gap-y-2">
				{#if lost}
					<StatusBadge tone="red" label={m.mail_sign_in_again()} />
					<span class="text-sm text-destructive">
						{lost.code === 'mail_oauth_ended'
							? m.mail_access_ended({ provider: String(lost.params.provider) })
							: reasonText(lost)}
					</span>
				{:else if access.signed_in_at}
					<StatusBadge tone="green" label={m.mail_signed_in()} />
					<span class="text-sm text-muted-foreground">
						{m.mail_signed_in_since({ day: formatDate(access.signed_in_at) })}
					</span>
					{#if !needed && redirectUri}
						<Button
							type="button"
							variant="outline"
							size="sm"
							class="ml-auto"
							busy={signingIn}
							disabled={!complete(dialog.form, mailbox)}
							onclick={signInAgain}
						>
							<LogIn aria-hidden="true" />
							{m.mail_sign_in_again()}
						</Button>
					{/if}
				{:else}
					<StatusBadge tone="yellow" label={m.mail_not_signed_in()} />
				{/if}
			</div>
		{/if}
		<div class="grid gap-4 sm:grid-cols-2">
			<Field.Field>
				<Field.Label for="mailbox-name">{m.field_name()}</Field.Label>
				<Input id="mailbox-name" bind:value={dialog.form.name} maxlength={LIMITS.name} />
			</Field.Field>
			<Field.Field>
				<HintLabel for="mailbox-way" label={m.mail_way()} hint={m.mail_way_hint()} />
				<Select id="mailbox-way" value={way} options={WAYS} onchange={wayChanged} />
			</Field.Field>
		</div>
		{#if !serverKnown(way)}
			<div class="grid gap-4 sm:grid-cols-2">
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
				<div class="grid grid-cols-[5rem_minmax(0,1fr)] gap-4">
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
						<HintLabel
							for="mailbox-security"
							label={m.mail_security()}
							hint={m.mail_security_hint()}
						/>
						<Select
							id="mailbox-security"
							value={dialog.form.security}
							options={securities}
							onchange={securityChanged}
						/>
					</Field.Field>
				</div>
			</div>
		{/if}
		{#if way === 'custom'}
			<div class="grid gap-4 sm:grid-cols-2">
				<Field.Field>
					<Field.Label for="mailbox-authorize-url">{m.mail_authorize_url()}</Field.Label>
					<Input
						id="mailbox-authorize-url"
						type="url"
						bind:value={dialog.form.authorizeUrl}
						oninput={dialog.forgetTest}
						maxlength={LIMITS.url}
						autocomplete="off"
						placeholder={m.mail_provider_url_placeholder()}
					/>
				</Field.Field>
				<Field.Field>
					<Field.Label for="mailbox-token-url">{m.mail_token_url()}</Field.Label>
					<Input
						id="mailbox-token-url"
						type="url"
						bind:value={dialog.form.tokenUrl}
						oninput={dialog.forgetTest}
						maxlength={LIMITS.url}
						autocomplete="off"
						placeholder={m.mail_provider_url_placeholder()}
					/>
				</Field.Field>
			</div>
		{/if}
		<div class={['grid gap-4', way !== 'google' && 'sm:grid-cols-2']}>
			<Field.Field>
				{#if oauth}
					<HintLabel
						for="mailbox-username"
						label={m.mail_username()}
						hint={m.mail_oauth_username_hint()}
					/>
				{:else}
					<Field.Label for="mailbox-username">{m.mail_username()}</Field.Label>
				{/if}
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
			{#if way === 'password'}
				{const stored = $derived(passwordStored(dialog.form, mailbox))}
				<Field.Field>
					<HintLabel
						for="mailbox-password"
						label={m.mail_password()}
						hint={secretHint(m.mail_password_hint(), stored)}
						hintId="mailbox-password-hint"
					/>
					<Input
						id="mailbox-password"
						type="password"
						bind:value={dialog.form.password}
						oninput={dialog.forgetTest}
						maxlength={LIMITS.password}
						autocomplete="new-password"
						placeholder={stored ? m.mail_password_stored() : undefined}
						aria-describedby="mailbox-password-hint"
					/>
				</Field.Field>
			{:else if way === 'microsoft'}
				<Field.Field>
					<HintLabel for="mailbox-tenant" label={m.mail_tenant()} hint={m.mail_tenant_hint()} />
					<Input
						id="mailbox-tenant"
						bind:value={dialog.form.tenant}
						oninput={dialog.forgetTest}
						maxlength={LIMITS.tenant}
						autocomplete="off"
						autocapitalize="none"
						spellcheck={false}
					/>
				</Field.Field>
			{:else if way === 'custom'}
				<Field.Field>
					<HintLabel for="mailbox-scopes" label={m.mail_scopes()} hint={m.mail_scopes_hint()} />
					<Input
						id="mailbox-scopes"
						bind:value={dialog.form.scopes}
						oninput={dialog.forgetTest}
						maxlength={LIMITS.scopes * LIMITS.scope}
						autocomplete="off"
						autocapitalize="none"
						spellcheck={false}
					/>
				</Field.Field>
			{/if}
		</div>
		{#if oauth}
			{const stored = $derived(secretStored(dialog.form, mailbox))}
			<div class="grid gap-4 sm:grid-cols-2">
				<Field.Field>
					<HintLabel
						for="mailbox-client-id"
						label={m.mail_client_id()}
						hint={m.mail_client_id_hint()}
					/>
					<Input
						id="mailbox-client-id"
						bind:value={dialog.form.clientId}
						oninput={dialog.forgetTest}
						maxlength={LIMITS.clientId}
						autocomplete="off"
						autocapitalize="none"
						spellcheck={false}
					/>
				</Field.Field>
				<Field.Field>
					<HintLabel
						for="mailbox-client-secret"
						label={m.mail_client_secret()}
						hint={secretHint(m.mail_client_secret_hint(), stored)}
						hintId="mailbox-client-secret-hint"
					/>
					<Input
						id="mailbox-client-secret"
						type="password"
						bind:value={dialog.form.clientSecret}
						maxlength={LIMITS.clientSecret}
						autocomplete="new-password"
						placeholder={stored ? m.mail_password_stored() : undefined}
						aria-describedby="mailbox-client-secret-hint"
					/>
				</Field.Field>
			</div>
			{#if redirectUri}
				<SecretField
					label={m.mail_redirect_uri()}
					value={redirectUri}
					tip={m.mail_redirect_uri_hint()}
				/>
			{:else if redirectUri === null}
				<Alert.Root variant="caution">
					<Alert.Description>{m.reason_mail_oauth_no_public_url()}</Alert.Description>
				</Alert.Root>
			{:else if redirectProblem}
				<LoadProblem problem={redirectProblem} onretry={loadRedirectUri} />
			{/if}
		{/if}
		{#if !needed}
			<div class="flex flex-wrap items-center gap-3">
				<Button
					type="button"
					variant="outline"
					busy={dialog.testing}
					disabled={!testable}
					onclick={dialog.test}
				>
					<PlugZap aria-hidden="true" />
					{m.mail_test()}
				</Button>
				{#if mailbox?.enabled}
					<Button type="button" variant="outline" busy={dialog.running} onclick={dialog.runNow}>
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
		{/if}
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
