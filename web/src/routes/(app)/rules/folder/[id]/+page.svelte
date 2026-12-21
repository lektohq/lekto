<script lang="ts">
	import { page } from '$app/state';
	import ChannelRuleDetail from '#lib/components/rules/ChannelRuleDetail.svelte';
	import { FOLDER_RULES } from '#lib/folder-rule-channel.ts';
</script>

<ChannelRuleDetail channel={FOLDER_RULES} id={page.params.id ?? ''} />
