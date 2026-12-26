<script lang="ts">
	import { onMount, untrack } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { intakeFolderHref, mailboxHref, tabLink } from '#lib/addresses.ts';
	import { focusAfterDelete } from '#lib/after-delete.ts';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { ChannelList } from '#lib/channel-list.svelte.ts';
	import ChannelSection from '#lib/components/system/ChannelSection.svelte';
	import FolderDialog from '#lib/components/system/FolderDialog.svelte';
	import MailboxDialog from '#lib/components/system/MailboxDialog.svelte';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import { events } from '#lib/events.svelte.ts';
	import * as folders from '#lib/intake-folders.ts';
	import { mailSignInError } from '#lib/mail-sign-in.ts';
	import * as mailboxes from '#lib/mailboxes.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { session } from '#lib/session.svelte.ts';
	import { switchFolder, switchMailbox } from '#lib/rules/switch.ts';

	// The tab "Eingangskanäle" of the page "System", for who manages the intake: the ways documents come in
	// besides the web UI and the API, one section each (`ChannelSection`): the mailboxes Lekto
	// fetches from and the folders it reads files from, one row each with the state of its runs,
	// its lines, the switch that pauses it and the pencil that opens its dialog. Its name opens
	// its page: what became of each mail or file. The end of a run shows in its row at once
	// (`mailbox.fetched`, `intake_folder.scanned`). A new folder only an admin makes, since only
	// an admin sets where it is (`set_intake_files`). The provider of a mailbox sends the browser
	// back here after a sign-in: a toast says that it went well, an alert why not.
	const mail = new ChannelList(() => unwrap(api.GET('/api/v1/mailboxes')));
	const folder = new ChannelList(() => unwrap(api.GET('/api/v1/intake-folders')));
	let mailOpen = $state(false);
	let mailEditing = $state<mailboxes.Mailbox | null>(null);
	let folderOpen = $state(false);
	let folderEditing = $state<folders.IntakeFolder | null>(null);

	const signInProblem = $derived(mailSignInError(page.url.searchParams.get('error')));

	onMount(() => {
		void mail.load();
		void folder.load();
		if (page.url.searchParams.has('signed_in')) {
			toast.success(m.mail_sign_in_done());
			// Once: not again when the page loads anew.
			void goto(tabLink('intake'), { replace: true, reset: false });
		}
	});

	// The end of a run shows in its row at once, and after a break of the stream the lists load
	// anew.
	onMount(() => events.on('mailbox.fetched', () => void mail.load()));
	onMount(() => events.on('intake_folder.scanned', () => void folder.load()));
	$effect(() => {
		if (events.generation === 0) return;
		untrack(() => {
			void mail.load();
			void folder.load();
		});
	});

	let newMailbox = $state<HTMLElement | null>(null);
	let newFolder = $state<HTMLElement | null>(null);

	function mailRow(mailbox: mailboxes.Mailbox) {
		return {
			href: mailboxHref(mailbox.id),
			openLabel: m.mailbox_open({ name: mailbox.name }),
			status: mailboxes.statusOf(mailbox),
			summary: mailboxes.summaryOf(mailbox),
			error: mailbox.status.error,
			cautions: mailboxes.cautions(mailbox),
			switchLabel: mailbox.enabled
				? m.mailbox_switch_off({ name: mailbox.name })
				: m.mailbox_switch_on({ name: mailbox.name }),
			editLabel: m.mailbox_edit_title({ name: mailbox.name })
		};
	}

	function folderRow(item: folders.IntakeFolder) {
		return {
			href: intakeFolderHref(item.id),
			openLabel: m.folder_open({ name: item.name }),
			status: folders.statusOf(item),
			summary: folders.summaryOf(item),
			error: item.status.error,
			cautions: folders.cautions(item),
			switchLabel: item.enabled
				? m.folder_switch_off({ name: item.name })
				: m.folder_switch_on({ name: item.name }),
			editLabel: m.folder_edit_title({ name: item.name })
		};
	}
</script>

<div class="flex flex-col gap-8">
	{#if signInProblem}
		<Alert.Root variant="caution">
			<Alert.Description>{signInProblem}</Alert.Description>
		</Alert.Root>
	{/if}
	<ChannelSection
		id="intake-mail"
		bind:newButton={newMailbox}
		title={m.intake_mail()}
		info={m.intake_mail_info()}
		newLabel={m.mailbox_new()}
		none={m.mailbox_none()}
		channels={mail.channels}
		problem={mail.problem}
		busy={mail.busy}
		row={mailRow}
		onretry={mail.load}
		oncreate={() => {
			mailEditing = null;
			mailOpen = true;
		}}
		onswitch={(mailbox, enabled) =>
			void mail.switch(mailbox.id, () => switchMailbox(mailbox.id, enabled))}
		onedit={(mailbox) => {
			mailEditing = mailbox;
			mailOpen = true;
		}}
	/>
	<ChannelSection
		id="intake-folder"
		bind:newButton={newFolder}
		title={m.intake_folder()}
		info={m.intake_folder_info()}
		newLabel={m.folder_new()}
		none={m.folder_none()}
		channels={folder.channels}
		problem={folder.problem}
		busy={folder.busy}
		row={folderRow}
		onretry={folder.load}
		oncreate={session.isAdmin
			? () => {
					folderEditing = null;
					folderOpen = true;
				}
			: undefined}
		onswitch={(item, enabled) => void folder.switch(item.id, () => switchFolder(item.id, enabled))}
		onedit={(item) => {
			folderEditing = item;
			folderOpen = true;
		}}
	/>
</div>

<MailboxDialog
	bind:open={mailOpen}
	mailbox={mailEditing}
	onsaved={mail.saved}
	ondeleted={(id) => {
		mail.deleted(id);
		focusAfterDelete(newMailbox, document.getElementById('intake-mail'));
	}}
/>
<FolderDialog
	bind:open={folderOpen}
	folder={folderEditing}
	onsaved={folder.saved}
	ondeleted={(id) => {
		folder.deleted(id);
		focusAfterDelete(newFolder, document.getElementById('intake-folder'));
	}}
/>
