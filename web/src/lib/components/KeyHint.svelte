<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-shell.md`.
	// The key of a shortcut (web/DESIGN.md, "Fields"): at the end of a search field `/` of the
	// search, F of the filters' search (`lib/key-shortcut.ts`), where it is a hint for the eye
	// only and a screen reader does not read it, the element says it by `aria-keyshortcuts`;
	// `spoken` where the key is the content itself (the list of shortcuts).
	let { key, spoken = false }: { key: string; spoken?: boolean } = $props();
</script>

<kbd
	class="rounded-md border bg-card px-1.5 font-mono text-micro leading-5 text-muted-foreground"
	aria-hidden={spoken ? undefined : 'true'}
>
	{key}
</kbd>
