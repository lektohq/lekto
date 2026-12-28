<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-shell.md`.
	import ShortcutTip from '#lib/components/ShortcutTip.svelte';
	import { SHORTCUTS } from '#lib/shortcuts.ts';
	import Plus from '@lucide/svelte/icons/plus';
	import Trash2 from '@lucide/svelte/icons/trash-2';
	import { untrack } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { formatNumber, quoted } from '#lib/i18n.ts';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import AsyncForm from '#lib/components/AsyncForm.svelte';
	import HintLabel from '#lib/components/HintLabel.svelte';
	import InfoHint from '#lib/components/InfoHint.svelte';
	import SecretDialog from '#lib/components/SecretDialog.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import Select from '#lib/components/Select.svelte';
	import SwitchRow from '#lib/components/SwitchRow.svelte';
	import TemplateInput from '#lib/components/templates/TemplateInput.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { Choice } from '#lib/components/ui/choice/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import { WEBHOOK_EVENT_TYPES } from '#lib/events.svelte.ts';
	import { FormIncomplete, reportError } from '#lib/errors.ts';
	import { MODEL_CALL_LABELS, type ModelCall } from '#lib/model-calls.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { session } from '#lib/session.svelte.ts';
	import { stillHere } from '#lib/still-here.ts';
	import { TIMEOUT_MINUTES } from '#lib/tasks.ts';
	import {
		BODY_LABELS,
		EVENT_LABELS,
		selectionVolume,
		volumeLevel,
		volumeText,
		WEBHOOK_LIMITS
	} from '#lib/webhooks.ts';
	import VolumeMeter from '#lib/components/VolumeMeter.svelte';
	import IconButton from '#lib/components/IconButton.svelte';
	import UnsavedGuard from '#lib/components/UnsavedGuard.svelte';

	type Webhook = components['schemas']['WebhookOut'];
	type Body = components['schemas']['BodyFormat'];
	// A header of the webhook's own. `kept`: the name it is stored under, its value hidden; left
	// empty, the value stays as it is, while the name is that one (HTTP spells it in any case).
	// Renamed, it is another header, which needs a value.
	type Header = { name: string; value: string; kept: string | null };
	const stillKept = (header: Header) =>
		header.kept !== null && header.kept.toLowerCase() === header.name.trim().toLowerCase();

	// The form of a webhook on its own page: create one
	// (`webhook` null) or change it. A new secret (creating a signed webhook, or switching
	// signing on) is shown once, here; `ondone` gets the webhook's id once it is saved and the
	// secret, if any, was seen.
	let {
		webhook = null,
		cancelHref,
		ondone
	}: {
		webhook?: Webhook | null;
		cancelHref: string;
		ondone: (id: string) => void;
	} = $props();

	// The form starts from the webhook as given; the page makes it anew for another one.
	const given = untrack(() => webhook);
	let name = $state(given?.name ?? '');
	let url = $state(given?.url ?? '');
	// What sets the webhook off, chosen on purpose: events (all or some), or
	// only rules, which is no event at all. Rules may send through or ask any webhook of their
	// owner either way.
	let trigger = $state<'events' | 'rules'>(given?.event_types.length === 0 ? 'rules' : 'events');
	let all = $state(
		given ? given.event_types.length === 0 || given.event_types.includes('*') : true
	);
	let types = $state<string[]>(given ? given.event_types.filter((type) => type !== '*') : []);
	let signed = $state(given?.signed ?? true);
	let headers = $state<Header[]>(
		(given?.headers ?? []).map((header) => ({ name: header, value: '', kept: header }))
	);
	let body = $state<Body>(given?.body ?? 'thin');
	let template = $state(given?.body_template ?? '');
	let openTasks = $state(given?.max_open_tasks ?? WEBHOOK_LIMITS.openTasks.default);
	// The model call the webhook answers instead of the language model ('' for none) and its
	// time to answer, in minutes. Only admins give it, to an admin's webhook (the API checks the
	// owner); one they see on another's webhook they may take away.
	let modelCall = $state<ModelCall | ''>(given?.model_call?.kind ?? '');
	let callMinutes = $state(
		given?.model_call ? given.model_call.timeout_seconds / 60 : TIMEOUT_MINUTES.default
	);
	// The secret to show once, and where to go after it.
	let secret = $state<{ webhook: string; value: string } | null>(null);
	let savedId = $state<string | null>(null);

	const modelCalls = $derived([
		{ value: '', label: m.webhook_model_call_none() },
		...Object.entries(MODEL_CALL_LABELS).map(([value, label]) => ({ value, label: label() }))
	]);
	const showsModelCall = $derived(
		session.isAdmin &&
			(!webhook || webhook.owner_id === session.user?.id || webhook.model_call !== null)
	);
	const callMinutesValid = $derived(
		modelCall === '' ||
			(Number.isFinite(callMinutes) &&
				callMinutes >= TIMEOUT_MINUTES.min &&
				callMinutes <= TIMEOUT_MINUTES.max)
	);

	const triggers = $derived([
		{ value: 'events', label: m.webhook_trigger_events() },
		{ value: 'rules', label: m.webhook_trigger_rules() }
	]);
	const eventsMissing = $derived(trigger === 'events' && !all && types.length === 0);
	// How many deliveries the chosen events bring for one document.
	const volume = $derived(selectionVolume(types, all));

	const bodies = $derived([
		{ value: 'thin', label: BODY_LABELS.thin(), hint: m.webhook_body_thin_hint() },
		{ value: 'full', label: BODY_LABELS.full(), hint: m.webhook_body_full_hint() },
		{ value: 'template', label: BODY_LABELS.template(), hint: m.webhook_body_template_hint() }
	]);
	const bodyHint = $derived(bodies.find((option) => option.value === body)?.hint ?? '');

	function modelCallBody() {
		return modelCall === ''
			? null
			: { kind: modelCall, timeout_seconds: Math.round(callMinutes * 60) };
	}

	// A new header needs a value; a kept one may stay empty (unchanged).
	const headersComplete = $derived(
		headers.every(
			(header) => header.name.trim() !== '' && (stillKept(header) || header.value !== '')
		)
	);
	// Only changed headers go to the API: a value that cannot be read any more is not asked for
	// when the headers were not touched.
	const headersChanged = $derived(
		headers.some((header) => header.value !== '' || !stillKept(header)) ||
			headers.map((header) => header.name.trim()).join('\n') !== (webhook?.headers ?? []).join('\n')
	);
	const openTasksValid = $derived(
		Number.isInteger(openTasks) &&
			openTasks >= WEBHOOK_LIMITS.openTasks.min &&
			openTasks <= WEBHOOK_LIMITS.openTasks.max
	);
	const templateMissing = $derived(body === 'template' && template.trim() === '');
	const incomplete = $derived(
		name.trim() === '' ||
			url.trim() === '' ||
			eventsMissing ||
			!headersComplete ||
			templateMissing ||
			!openTasksValid ||
			!callMinutesValid
	);
	// Sent once while incomplete: from then on what is missing is marked.
	let tried = $state(false);
	const marked = (missing: boolean) => (tried && missing) || undefined;

	function headerBody() {
		return headers.map((header) =>
			header.value === ''
				? { name: header.name.trim() }
				: { name: header.name.trim(), value: header.value }
		);
	}

	// Whether the form differs from how it opened, to ask before that is lost. Held against
	// what it holds, not against events; what is typed back is no change. Not asked once saved
	// (`leaving`).
	const held = () =>
		JSON.stringify([
			name,
			url,
			trigger,
			all,
			types,
			signed,
			headers,
			body,
			template,
			openTasks,
			modelCall,
			callMinutes
		]);
	const opened = untrack(held);
	const changed = $derived(held() !== opened);
	let leaving = $state(false);

	type Saved = { id: string; secret: string | null };

	/** Saved: on to the webhook's page, once a new secret was seen. */
	function done(saved: Saved) {
		leaving = true;
		if (saved.secret) {
			savedId = saved.id;
			secret = { webhook: name.trim(), value: saved.secret };
		} else {
			ondone(saved.id);
		}
	}

	const here = stillHere();
	async function save() {
		if (incomplete) {
			tried = true;
			throw new FormIncomplete();
		}
		const still = here();
		try {
			const saved = await send();
			// Its new secret stands in this form alone.
			const unseen = saved.secret !== null && !still();
			if (unseen)
				toast.warning(m.webhook_saved(), {
					description: m.webhook_secret_unseen({ names: quoted(name.trim()) })
				});
			else toast.success(m.webhook_saved());
			if (still()) done(saved);
		} catch (error) {
			if (still()) throw error;
			reportError(error);
		}
	}

	/** The webhook as the form has it, created or changed, and its new secret if it got one. */
	async function send(): Promise<Saved> {
		const event_types = trigger === 'rules' ? [] : all ? ['*'] : types;
		const content = {
			body,
			body_template: body === 'template' ? template : null,
			max_open_tasks: openTasks,
			...(showsModelCall ? { model_call: modelCallBody() } : {})
		};
		if (webhook) {
			await unwrap(
				api.PATCH('/api/v1/webhooks/{id}', {
					params: { path: { id: webhook.id } },
					body: {
						name: name.trim(),
						url: url.trim(),
						event_types,
						...content,
						...(headersChanged ? { headers: headerBody() } : {})
					}
				})
			);
			const path = { params: { path: { id: webhook.id } } };
			let newSecret: string | null = null;
			if (signed && !webhook.signed)
				newSecret = (await unwrap(api.POST('/api/v1/webhooks/{id}/secret', path))).secret;
			if (!signed && webhook.signed) await unwrap(api.DELETE('/api/v1/webhooks/{id}/secret', path));
			return { id: webhook.id, secret: newSecret };
		}
		return unwrap(
			api.POST('/api/v1/webhooks', {
				body: {
					name: name.trim(),
					url: url.trim(),
					event_types,
					// A new webhook starts on; its switch pauses it.
					active: true,
					signed,
					...content,
					headers: headers.map((header) => ({ name: header.name.trim(), value: header.value }))
				}
			})
		);
	}
</script>

<UnsavedGuard dirty={changed && !leaving} />

<AsyncForm class="flex max-w-3xl flex-col gap-6" action={save} ondone={() => {}}>
	{#snippet children({ busy, error })}
		<Field.Field>
			<Field.Label for="wh-name">{m.field_name()}</Field.Label>
			<Input
				id="wh-name"
				bind:value={name}
				maxlength={WEBHOOK_LIMITS.name}
				required
				aria-invalid={marked(name.trim() === '')}
			/>
		</Field.Field>
		<Field.Field>
			<HintLabel
				for="wh-url"
				label={m.webhook_url()}
				hint={m.webhook_url_hint()}
				hintId="wh-url-hint"
			/>
			<Input
				id="wh-url"
				type="url"
				bind:value={url}
				maxlength={WEBHOOK_LIMITS.url}
				required
				aria-invalid={marked(url.trim() === '')}
				aria-describedby="wh-url-hint"
			/>
		</Field.Field>
		<div class="flex flex-col gap-2">
			<span id="wh-trigger" class="text-sm font-medium">{m.webhook_trigger()}</span>
			<Segmented
				bind:value={() => trigger, (next) => (trigger = next as 'events' | 'rules')}
				options={triggers}
				labelledby="wh-trigger"
			/>
			{#if trigger === 'rules'}
				<p class="text-sm text-muted-foreground">{m.webhook_trigger_rules_hint()}</p>
			{:else}
				<p class="text-sm text-muted-foreground">{m.webhook_trigger_events_hint()}</p>
				<fieldset
					class="mt-1 flex flex-col gap-2"
					aria-describedby={eventsMissing ? 'wh-events-missing' : undefined}
				>
					<legend class="sr-only">{m.webhook_events()}</legend>
					<SwitchRow
						bind:checked={all}
						label={m.webhook_events_all()}
						line={m.webhook_events_all_line()}
						class="max-w-md"
					/>
					{#if !all}
						{#each WEBHOOK_EVENT_TYPES as type (type)}
							<!-- How often the event comes for one document, in words and as
							     bars. -->
							<div class="ml-6 flex max-w-md items-center justify-between gap-4">
								<Choice value={type} bind:group={types}>{EVENT_LABELS[type]()}</Choice>
								<span
									class="flex shrink-0 items-center gap-2 text-xs text-muted-foreground tabular-nums"
								>
									{volumeText(type)}
									<VolumeMeter level={volumeLevel(type)} />
								</span>
							</div>
						{/each}
					{/if}
				</fieldset>
				{#if eventsMissing}
					<p
						id="wh-events-missing"
						class={tried ? 'text-sm text-destructive' : 'text-sm text-muted-foreground'}
					>
						{m.webhook_events_missing()}
					</p>
				{:else}
					<p class="text-sm text-muted-foreground">
						{volume.least === volume.most
							? m.webhook_volume_total_exact({ count: formatNumber(volume.least) })
							: m.webhook_volume_total_range({
									least: formatNumber(volume.least),
									most: formatNumber(volume.most)
								})}
						{#if volume.steps.most > 0}
							{m.webhook_volume_steps({
								least: formatNumber(volume.steps.least),
								most: formatNumber(volume.steps.most)
							})}
						{/if}
					</p>
				{/if}
			{/if}
		</div>
		<div class="flex flex-col gap-2">
			<span id="wh-body" class="text-sm font-medium">{m.webhook_body()}</span>
			<Segmented
				bind:value={() => body, (next) => (body = next as Body)}
				options={bodies}
				labelledby="wh-body"
			/>
			<p class="text-sm text-muted-foreground">{bodyHint}</p>
			{#if body === 'template'}
				<TemplateInput
					id="wh-template"
					bind:value={template}
					label={m.webhook_body_template()}
					purpose="webhook"
					maxlength={WEBHOOK_LIMITS.body}
					invalid={tried && templateMissing}
				/>
			{/if}
		</div>
		<fieldset class="flex flex-col gap-2" aria-labelledby="wh-headers-label">
			<div class="mb-1 flex items-center gap-1">
				<span id="wh-headers-label" class="text-sm font-medium">{m.webhook_headers()}</span>
				<InfoHint text={m.webhook_headers_hint()} about={m.webhook_headers()} />
			</div>
			{#each headers as header, index (index)}
				<div class="flex items-center gap-2">
					<Input
						aria-label={m.webhook_header_name()}
						class="font-mono"
						bind:value={header.name}
						maxlength={WEBHOOK_LIMITS.headerName}
						required
						aria-invalid={marked(header.name.trim() === '')}
					/>
					<!-- A header's value is no password of the person: no manager offers to make or keep
					     one; masked all the same. -->
					<Input
						aria-label={m.webhook_header_value()}
						type="password"
						autocomplete="off"
						data-1p-ignore
						data-lpignore="true"
						data-bwignore
						data-form-type="other"
						class="font-mono"
						placeholder={stillKept(header) ? m.webhook_header_kept() : ''}
						bind:value={header.value}
						maxlength={WEBHOOK_LIMITS.headerValue}
						aria-invalid={marked(!stillKept(header) && header.value === '')}
					/>
					<IconButton
						type="button"
						label={m.webhook_header_remove({ name: header.name })}
						onclick={() => headers.splice(index, 1)}
					>
						<Trash2 aria-hidden="true" />
					</IconButton>
				</div>
			{/each}
			<div>
				<Button
					type="button"
					variant="outline"
					disabled={headers.length >= WEBHOOK_LIMITS.headers}
					onclick={() => headers.push({ name: '', value: '', kept: null })}
				>
					<Plus aria-hidden="true" />
					{m.webhook_header_add()}
				</Button>
			</div>
		</fieldset>
		<Field.Field>
			<HintLabel
				for="wh-open-tasks"
				label={m.webhook_open_tasks()}
				hint={m.webhook_open_tasks_hint()}
				hintId="wh-open-tasks-hint"
			/>
			<Input
				id="wh-open-tasks"
				type="number"
				min={WEBHOOK_LIMITS.openTasks.min}
				max={WEBHOOK_LIMITS.openTasks.max}
				step={1}
				class="max-w-32"
				bind:value={openTasks}
				required
				aria-invalid={!openTasksValid || undefined}
				aria-describedby="wh-open-tasks-hint wh-open-tasks-rule"
			/>
			<Field.Description id="wh-open-tasks-rule">
				{m.webhook_open_tasks_rule({
					min: formatNumber(WEBHOOK_LIMITS.openTasks.min),
					max: formatNumber(WEBHOOK_LIMITS.openTasks.max)
				})}
			</Field.Description>
		</Field.Field>
		{#if showsModelCall}
			<div class="flex flex-wrap items-end gap-3">
				<Field.Field class="min-w-48 flex-1">
					<HintLabel
						for="wh-model-call"
						label={m.webhook_model_call()}
						hint={m.webhook_model_call_hint()}
						hintId="wh-model-call-hint"
					/>
					<Select
						id="wh-model-call"
						value={modelCall}
						options={modelCalls}
						onchange={(next) => (modelCall = next as ModelCall | '')}
					/>
				</Field.Field>
				{#if modelCall !== ''}
					<Field.Field class="w-40">
						<Field.Label for="wh-model-call-time">{m.webhook_model_call_time()}</Field.Label>
						<Input
							id="wh-model-call-time"
							type="number"
							min={TIMEOUT_MINUTES.min}
							max={TIMEOUT_MINUTES.max}
							step={0.5}
							aria-invalid={!callMinutesValid || undefined}
							bind:value={callMinutes}
						/>
					</Field.Field>
				{/if}
			</div>
		{/if}
		<SwitchRow
			bind:checked={signed}
			label={m.webhook_signed()}
			line={m.webhook_signed_line()}
			hint={m.webhook_signed_hint()}
		/>
		<div class="flex flex-col gap-3 border-t pt-4">
			{#if error}<Field.Error>{error}</Field.Error>{/if}
			<div class="flex flex-wrap justify-end gap-2">
				<Button href={cancelHref} variant="ghost" data-discards>{m.cancel()}</Button>
				<ShortcutTip shortcut={SHORTCUTS.dialogSubmit} label={webhook ? m.save() : m.create()}>
					{#snippet children(props)}
						<Button {...props} type="submit" {busy}>
							{webhook ? m.save() : m.create()}
						</Button>
					{/snippet}
				</ShortcutTip>
			</div>
		</div>
	{/snippet}
</AsyncForm>

<SecretDialog
	secret={secret?.value ?? null}
	title={m.webhook_secret_title({ name: secret?.webhook ?? '' })}
	description={m.webhook_secret_hint()}
	onclose={() => (secret = null)}
	ondone={() => savedId && ondone(savedId)}
/>
